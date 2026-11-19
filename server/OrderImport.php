<?php
namespace Household;

use DateTimeImmutable;
use InvalidArgumentException;

final class UnrecognizedOrderFormat extends InvalidArgumentException
{
    public function __construct(string $message, public readonly string $tableText='')
    {
        parent::__construct($message);
    }
}

/** Local order/template normalization. Order headers, contacts and SKU text never enter items. */
class OrderImport
{
    public const MAX_RECORDS = 20000;
    private static function rules():array
    {
        static $rules=null;
        return $rules??=json_decode(file_get_contents(__DIR__.'/order-import-rules.json'),true,512,JSON_THROW_ON_ERROR);
    }
    public function __construct(private Store $store) {}

    public function preview(array $body): array
    {
        return $this->store->withItemContext(fn()=>$this->readPreview($body));
    }

    private function readPreview(array $body): array
    {
        $errors=[]; $warnings=[]; $raw=[]; $files=[]; $unrecognized=null;
        if (isset($body['files'])) {
            if (!is_array($body['files']) || !$body['files'] || count($body['files'])>30) throw new InvalidArgumentException('请选择1至30个文件');
            $totalBytes=0;
            foreach ($body['files'] as $index=>$file) {
                $name=basename(str_replace('\\','/',(string)($file['name']??('文件'.($index+1)))));
                $files[$name]??=['name'=>$name,'rows'=>0,'records'=>0];
                try {
                    $content=base64_decode((string)($file['content_base64']??''),true);
                    if ($content===false || $content==='') throw new InvalidArgumentException('文件内容为空或编码不正确');
                    $totalBytes+=strlen($content);
                    if (strlen($content)>8*1024*1024 || $totalBytes>25*1024*1024) throw new InvalidArgumentException('单文件最多8MB，整批最多25MB');
                    $format=strtolower(pathinfo($name,PATHINFO_EXTENSION));
                    $parsed=$this->parseFile($content,$format,$name);
                    foreach ($parsed as $row) $raw[]=$row;
                } catch (\Throwable $error) {
                    if (count($body['files'])===1 && $error instanceof UnrecognizedOrderFormat) $unrecognized=$error;
                    $errors[]=['row'=>0,'file'=>$name,'message'=>$error->getMessage()];
                }
            }
        } elseif (isset($body['records'])) {
            if (!is_array($body['records']) || !array_is_list($body['records'])) throw new InvalidArgumentException('物品记录应为数组');
            foreach ($body['records'] as $index=>$record) $raw[]=['data'=>$record,'row'=>$index+2,'file'=>'手动记录','sheet'=>'','order'=>false];
        } else {
            $format=strtolower((string)($body['format']??'csv'));
            try { $raw=$this->parseFile((string)($body['content']??''),$format,'粘贴内容'); }
            catch (UnrecognizedOrderFormat $error) {
                if (($body['assistant_inspect']??false)!==true) throw $error;
                $unrecognized=$error; $errors[]=['row'=>0,'message'=>$error->getMessage()];
            }
        }
        if (count($raw)>self::MAX_RECORDS) throw new InvalidArgumentException('一次最多导入20,000条物品');
        $knownSources=array_fill_keys(array_column($this->store->all('SELECT source_key FROM import_sources'),'source_key'),true);
        $knownNames=array_fill_keys(array_column($this->store->all('SELECT DISTINCT name FROM items'),'name'),true);
        $normalized=[]; $seen=[]; $counts=[]; $quantity=0; $uncategorized=0; $missing=0; $duplicates=0; $already=0;
        foreach ($raw as $source) {
            $file=$source['file']; $files[$file]??=['name'=>$file,'rows'=>0,'records'=>0]; $files[$file]['rows']++;
            try {
                $record=$this->normalize($source['data'],$source);
                $key=$record['_source_key']??null;
                $record['_duplicate_in_batch']=$key!==null && isset($seen[$key]);
                $record['_already_imported']=$key!==null && isset($knownSources[$key]);
                if ($record['_duplicate_in_batch']) $duplicates++;
                elseif ($record['_already_imported']) $already++;
                if ($key!==null) $seen[$key]=true;
                // Preview uses the exact save contract without writes, savepoints or history.
                $this->store->validateItem($record);
                $normalized[]=$record; $files[$file]['records']++;
                $quantity+=(float)$record['quantity'];
                $category=$record['category']; $counts[$category]??=['category'=>$category,'count'=>0,'quantity'=>0];
                $counts[$category]['count']++; $counts[$category]['quantity']+=(float)$record['quantity'];
                if ($category==='未分类') $uncategorized++;
                if ($record['_expiry_policy']==='needs_expiry') $missing++;
                if ($record['_quantity_defaulted']) $warnings[]=['row'=>$source['row'],'file'=>$file,'sheet'=>$source['sheet'],'message'=>'未提供数量列，按1件录入，请核对'];
                if (!$source['order'] && $key===null && isset($knownNames[$record['name']])) $warnings[]=['row'=>$source['row'],'file'=>$file,'sheet'=>$source['sheet'],'message'=>'已有同名物品，会新增一条记录'];
            } catch (\Throwable $error) { $errors[]=['row'=>$source['row'],'file'=>$file,'sheet'=>$source['sheet'],'message'=>$error->getMessage()]; }
        }
        if (!$raw && !$errors) $errors[]=['row'=>0,'message'=>'没有读取到物品记录'];
        return [
            'records'=>$normalized,'errors'=>$errors,'warnings'=>$warnings,
            ...(($body['assistant_inspect']??false)===true ? ['recognized'=>$unrecognized===null,'extraction_text'=>$unrecognized?->tableText] : []),
            'hash'=>hash('sha256',json_encode($normalized)), 'can_commit'=>!$errors && count($normalized)>($duplicates+$already),
            'summary'=>['source_rows'=>count($raw),'records'=>count($normalized),'total_quantity'=>$quantity,
                'uncategorized'=>$uncategorized,'duplicates'=>$duplicates,'already_imported'=>$already,
                'shelf_life_missing'=>$missing,'category_counts'=>array_values($counts),'files'=>array_values($files)]
        ];
    }

    private function parseFile(string $content,string $format,string $file):array
    {
        if ($format==='xlsx') {
            require_once __DIR__.'/XlsxReader.php';
            $path=tempnam(sys_get_temp_dir(),'household-xlsx-');
            if ($path===false) throw new InvalidArgumentException('无法创建临时文件');
            try {
                file_put_contents($path,$content);
                $sheets=XlsxReader::read($path); $result=[]; $unrecognized=[]; $matched=false;
                foreach ($sheets as $sheet) {
                    $nonempty=false;
                    foreach ($sheet['rows'] as $row) if (array_filter($row['cells'],fn($v)=>trim((string)$v)!=='')) { $nonempty=true; break; }
                    if (!$nonempty) continue;
                    try { $result=[...$result,...$this->table($sheet['rows'],$file,$sheet['name'])]; $matched=true; }
                    catch (UnrecognizedOrderFormat $error) { $unrecognized[]=$error; }
                }
                if ($unrecognized) {
                    if ($matched) throw new InvalidArgumentException($unrecognized[0]->getMessage());
                    throw new UnrecognizedOrderFormat($unrecognized[0]->getMessage(),implode("\n",array_column($unrecognized,'tableText')));
                }
                return $result;
            } finally { unlink($path); }
        }
        if ($format==='json') {
            $rows=json_decode(preg_replace('/^\xEF\xBB\xBF/','',$content),true,512,JSON_THROW_ON_ERROR);
            if (!is_array($rows)||!array_is_list($rows)||($rows&&!array_filter($rows,fn($row)=>is_array($row)&&array_filter(array_keys($row),fn($key)=>$this->key((string)$key)==='name')))) throw new UnrecognizedOrderFormat('JSON应为物品数组');
            $result=[]; foreach ($rows as $i=>$row) $result[]=['data'=>$row,'row'=>$i+1,'file'=>$file,'sheet'=>'','order'=>false];
            return $result;
        }
        if ($format!=='csv') throw new InvalidArgumentException('请使用.xlsx、.csv或.json文件；旧版.xls请先另存为.xlsx');
        $stream=fopen('php://temp','r+');
        try {
            fwrite($stream,preg_replace('/^\xEF\xBB\xBF/','',$content)); rewind($stream); $rows=[]; $number=0;
            while (($cells=fgetcsv($stream,0,',','"',''))!==false) {
                $number++; if ($cells===[null]) continue;
                $rows[]=['row'=>$number,'cells'=>$cells];
            }
            return $this->table($rows,$file,'');
        } finally { fclose($stream); }
    }

    private function table(array $rows,string $file,string $sheet):array
    {
        $headers=null; $result=[]; $order=false;
        foreach ($rows as $row) {
            $cells=$row['cells'];
            if (!array_filter($cells,fn($v)=>trim((string)$v)!=='')) continue;
            if ($headers===null) {
                $candidate=[];
                foreach ($cells as $column=>$value) $candidate[$column]=$this->key((string)$value);
                if (!in_array('name',$candidate,true)) {
                    if ($row['row']>50) break;
                    continue;
                }
                $headers=$candidate; $order=in_array('_order_id',$headers,true);
                $mapped=array_filter($headers,fn($h)=>$h!=='');
                if (count($mapped)!==count(array_unique($mapped))) throw new InvalidArgumentException('表头中存在重复列');
                continue;
            }
            $data=[];
            foreach ($headers as $column=>$header) if ($header!=='') $data[$header]=$cells[$column]??'';
            $result[]=['data'=>$data,'row'=>$row['row'],'file'=>$file,'sheet'=>$sheet,'order'=>$order];
        }
        if ($headers===null) {
            $tableText='';
            if ($sheet!=='') {
                $tableText=$sheet."\n";
                foreach ($rows as $row) {
                    if (strlen($tableText)>60000) break;
                    $tableText.=implode("\t",$row['cells'])."\n";
                }
            }
            throw new UnrecognizedOrderFormat(($sheet!==''?'工作表“'.$sheet.'”：':'').'找不到物品名称列',$tableText);
        }
        return $result;
    }

    private function key(string $key):string
    {
        $key=trim(preg_replace('/^\xEF\xBB\xBF/','',$key));
        return self::rules()['aliases'][$key]??$key;
    }

    private function normalize(mixed $raw,array $source):array
    {
        if (!is_array($raw)) throw new InvalidArgumentException('物品记录格式不正确');
        $row=[]; foreach ($raw as $key=>$value) $row[$this->key((string)$key)]=$value;
        foreach(['name','category','quantity','unit','purchased_date','due_date','produced_date','shelf_life_days','location','state','brand','note','price','min_quantity','reminder_days','season','_order_id','_sku'] as $field){
            if(isset($row[$field])&&!is_scalar($row[$field]))throw new InvalidArgumentException('表格字段应为文字、数字或日期');
        }
        if (isset($row['_order_id']) && trim((string)$row['_order_id'])!=='') $source['order']=true;
        $name=$this->store->text($row,'name','名称');
        [$inferred,$reason,$defaultPolicy]=$this->classify($name);
        $category=trim((string)($row['category']??''));
        if ($category==='') $category=$inferred;
        elseif (in_array($category,['衣服','服装','服饰'],true)) $category='衣物';
        if ($category!==$inferred) { $reason='沿用表格分类'; $defaultPolicy=$this->policy($category,$name); }
        $defaulted=!array_key_exists('quantity',$row)||$row['quantity']==='';
        $rawQuantity=$defaulted?1:$row['quantity']; $unit=trim((string)($row['unit']??''));
        if (is_string($rawQuantity)&&preg_match('/^\s*(\d+(?:\.\d+)?)\s*(件|个|盒|瓶|包|袋|套|双|条|本|支|节|卷|块|只|把|台|张)\s*$/u',$rawQuantity,$match)) { $rawQuantity=$match[1]; if ($unit==='') $unit=$match[2]; }
        $quantity=$this->store->number($rawQuantity,0,'数量');
        if ($source['order'] && $quantity<=0) throw new InvalidArgumentException('订单商品数量必须大于0');
        $purchase=$this->date($row['purchased_date']??null);
        $due=$this->date($row['due_date']??null);
        $shelf=null; $shelfNote='';
        $rawShelf=$row['shelf_life_days']??null;
        if ($rawShelf!==null && $rawShelf!=='') {
            if (preg_match('/^(\d+)\s*(天|日)?$/u',trim((string)$rawShelf),$match)) {
                $shelf=(int)$match[1];
                if($shelf>100000)throw new InvalidArgumentException('保质期需要填写有效天数');
            }
            elseif (preg_match('/^\d+\s*(个月|月|年)$/u',trim((string)$rawShelf))) $shelfNote='表中保质期：'.trim((string)$rawShelf).'；请核对实际到期日';
            else throw new InvalidArgumentException('保质期请填写天数，或明确的“月/年”');
        }
        if ($due===null && $shelf!==null && !empty($row['produced_date'])) $due=(new DateTimeImmutable($this->date($row['produced_date'])))->modify('+'.$shelf.' days')->format('Y-m-d');
        if ($category==='衣物') { $due=null; $shelf=null; $policy='purchase_only'; }
        elseif ($due!==null) $policy='explicit_expiry';
        elseif ($shelf!==null) $policy='shelf_life_known';
        else $policy=$defaultPolicy;
        $tags=$row['tags']??[];
        if (is_string($tags)) $tags=array_values(array_filter(array_map('trim',preg_split('/[|、,，]/u',$tags)),fn($tag)=>$tag!==''));
        $notes=[];
        // The order export's SKU, money, order number and links are intentionally not copied.
        if (!$source['order'] && isset($row['note'])) $notes[]=(string)$row['note'];
        if ($source['order']) $notes[]='数量为订单购买件数，当前余量待核对';
        if ($source['order']) $notes[]='订单导入：'.$source['file'].($source['sheet']!==''?' / '.$source['sheet']:'').' / 第'.$source['row'].'行';
        if ($policy==='needs_expiry') $notes[]='保质期待补充：订单未提供可靠的生产日期或到期日期';
        if ($shelfNote!=='') $notes[]=$shelfNote;
        $record=[
            'name'=>$name,'quantity'=>$quantity,'unit'=>$unit?:'件','category'=>$category,
            'purchased_date'=>$purchase,'due_date'=>$due,'shelf_life_days'=>$shelf,
            'location'=>trim((string)($row['location']??'')), 'state'=>trim((string)($row['state']??($source['order']?'待核对':''))),
            'brand'=>trim((string)($row['brand']??'')), 'tags'=>$tags,
            'note'=>implode("\n",array_filter($notes,fn($v)=>$v!=='')),
            'price'=>$source['order']?null:($row['price']??null),
            'min_quantity'=>$row['min_quantity']??null,'reminder_days'=>$row['reminder_days']??$this->store->defaultReminderDays(),
            'season'=>$row['season']??'','custom_values'=>$row['custom_values']??[],
            '_row'=>$source['row'],'_source_file'=>$source['file'],'_sheet'=>$source['sheet'],
            '_classification_reason'=>$reason,'_expiry_policy'=>$policy,'_quantity_defaulted'=>$defaulted
        ];
        $order=trim((string)($row['_order_id']??''));
        if ($source['order'] && $order!=='') $record['_source_key']=hash('sha256',json_encode(['order-line-v1',$order,$name,trim((string)($row['_sku']??''))],JSON_UNESCAPED_UNICODE));
        return $record;
    }

    private function date(mixed $value):?string
    {
        if ($value===null || trim((string)$value)==='') return null;
        $value=trim((string)$value," \t\n\r\0\x0B'");
        if (is_numeric($value) && (float)$value>10000 && (float)$value<100000) $value=(new DateTimeImmutable('1899-12-30'))->modify('+'.(int)$value.' days')->format('Y-m-d');
        $value=preg_replace('/年|\//u','-',$value); $value=preg_replace('/月/u','-',$value); $value=str_replace('日','',$value);
        if (preg_match('/^(\d{4})-(\d{1,2})-(\d{1,2})(?:[ T].*)?$/u',$value,$match)) $value=sprintf('%04d-%02d-%02d',(int)$match[1],(int)$match[2],(int)$match[3]);
        return $this->store->date($value);
    }

    /** Classification uses explicit product words, never order status or model pack sizes. */
    public function classify(string $name):array
    {
        $text=function_exists('mb_strtolower')?mb_strtolower($name,'UTF-8'):strtolower($name);
        if (preg_match('/'.self::rules()['virtual'].'/u',$text)) return ['未分类','服务或虚拟记录，保留为未分类','none'];
        $rules=self::rules()['keywords'];
        $scores=[]; $matched=[];
        foreach ($rules as $category=>$keywords) foreach ($keywords as $keyword) {
            if (!str_contains($text,$keyword)) continue;
            $score=10+min(8,preg_match_all('/./u',$keyword))/10;
            if (($scores[$category]??0)<$score) { $scores[$category]=$score; $matched[$category]=$keyword; }
        }
        foreach (self::rules()['overrides'] as $rule) {
            if (preg_match('/'.$rule['pattern'].'/u',$text,$match)) {
                $scores[$rule['category']]=$rule['score'];
                $matched[$rule['category']]=$match[0];
            }
        }
        if (preg_match('/(?<![a-z])(?:pla|petg|tpu|abs)(?![a-z])/iu',$text)) { $scores['工具']=max($scores['工具']??0,11); $matched['工具']='打印材料'; }
        if (!$scores) return ['未分类','未匹配明确商品关键词','none'];
        arsort($scores); $categories=array_keys($scores);
        if (count($categories)>1 && abs($scores[$categories[0]]-$scores[$categories[1]])<0.001) return ['未分类','关键词跨类别且无法可靠区分','none'];
        $category=$categories[0];
        return [$category,'匹配“'.$matched[$category].'”',$this->policy($category,$name)];
    }

    private function policy(string $category,string $name):string
    {
        if ($category==='衣物'||$category==='家电'||$category==='工具') return 'purchase_only';
        if ($category==='食品'||$category==='药品') return 'needs_expiry';
        if ($category==='日用品') return preg_match('/'.self::rules()['durable_daily'].'/u',$name)?'purchase_only':'needs_expiry';
        return 'none';
    }
}
