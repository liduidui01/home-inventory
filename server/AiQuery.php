<?php
namespace Household;

use DateTimeImmutable;
use InvalidArgumentException;

/** Read-only inventory tools. Provider summaries are constructed from a strict whitelist. */
trait AiQuery
{
    private static function aiQueryText(mixed $value,int $limit,bool $nonempty=false):string{
        if(!is_string($value)||!mb_check_encoding($value,'UTF-8')||mb_strlen($value,'UTF-8')>$limit||preg_match('/[\x00-\x08\x0B\x0C\x0E-\x1F\x7F-\x{009F}]/u',$value))throw new InvalidArgumentException('AI 查询文字格式不正确');
        $normal=self::aiQueryNormalize($value);
        if($nonempty&&$normal==='')throw new InvalidArgumentException('AI 查询文字不能为空');
        return $normal;
    }
    private static function aiQueryNormalize(string $value):string{
        $normal=\Normalizer::normalize($value,\Normalizer::FORM_KC);
        if($normal===false)throw new InvalidArgumentException('AI 查询文字格式不正确');
        return trim(preg_replace('/[\s\p{Z}]+/u',' ',mb_strtolower($normal,'UTF-8')));
    }
    private static function aiQueryDate(mixed $value):string{
        if(!is_string($value)||!preg_match('/^([0-9]{4})-([0-9]{2})-([0-9]{2})$/D',$value,$m)||!checkdate((int)$m[2],(int)$m[3],(int)$m[1]))throw new InvalidArgumentException('AI 查询日期格式不正确');
        return $value;
    }
    private static function aiQueryPath(string $value):array{
        $parts=array_map('trim',explode('/',$value));
        if(in_array('',$parts,true))throw new InvalidArgumentException('AI 查询位置路径不正确');
        return $parts;
    }
    private function aiQueryInput(mixed $raw):array{
        if(!is_array($raw)||($raw!==[]&&array_is_list($raw)))throw new InvalidArgumentException('AI 查询条件应为对象');
        $this->aiKeys($raw,explode(' ','text ids categories semantic_group location scope status purchased_from purchased_to due_from due_to quantity_min quantity_max'));
        $q=['scope'=>'active','status'=>'all'];
        foreach(['scope'=>['active','archived','all'],'status'=>['all','expired','expiring','low_stock'],'semantic_group'=>['food','electronics']] as $key=>$allowed)if(array_key_exists($key,$raw)){
            if(!in_array($raw[$key],$allowed,true))throw new InvalidArgumentException('AI 查询范围不正确');$q[$key]=$raw[$key];
        }
        if(array_key_exists('text',$raw))$q['text']=self::aiQueryText($raw['text'],500);
        if(array_key_exists('location',$raw))$q['location']=self::aiQueryPath(self::aiQueryText($raw['location'],1000,true));
        foreach(['ids'=>200,'categories'=>100] as $key=>$limit)if(array_key_exists($key,$raw)){
            if(!is_array($raw[$key])||!array_is_list($raw[$key])||count($raw[$key])>$limit)throw new InvalidArgumentException('AI 查询列表不正确');
            $list=[];
            foreach($raw[$key] as $value){
                if($key==='ids'){if(!is_int($value)||$value<1||$value>9007199254740991)throw new InvalidArgumentException('AI 物品编号不正确');}
                else $value=self::aiQueryText($value,200,true);
                if(!in_array($value,$list,true))$list[]=$value;
            }
            $q[$key]=$list;
        }
        foreach(['purchased_from','purchased_to','due_from','due_to'] as $key)if(array_key_exists($key,$raw))$q[$key]=self::aiQueryDate($raw[$key]);
        foreach(['quantity_min','quantity_max'] as $key)if(array_key_exists($key,$raw)){
            $value=$raw[$key];if((!is_int($value)&&!is_float($value))||!is_finite((float)$value)||$value<0)throw new InvalidArgumentException('AI 查询数量不正确');$q[$key]=$value;
        }
        foreach([['purchased_from','purchased_to'],['due_from','due_to'],['quantity_min','quantity_max']] as [$from,$to])if(isset($q[$from],$q[$to])&&$q[$from]>$q[$to])throw new InvalidArgumentException('AI 查询范围起点不能大于终点');
        return $q;
    }
    private static function aiQueryContains(string $text,array $terms):bool{
        foreach($terms as $term)if(str_contains($text,$term))return true;return false;
    }
    private static function aiQueryProductTerm(string $text,array $terms):bool{
        foreach($terms as $term)if(preg_match('/'.preg_quote($term,'/').'(?:$|[\s\p{Z}\p{P}\p{S}a-z0-9])/u',$text))return true;return false;
    }
    private static function aiQueryGroup(array $row,array $rules):?string{
        $category=self::aiQueryNormalize($row['category']);
        if(self::aiQueryContains($category,$rules['electronics_categories']))return 'electronics';
        if(self::aiQueryContains($category,$rules['food_categories']))return 'food';
        if(self::aiQueryContains($category,$rules['excluded_categories']))return null;
        $text=self::aiQueryNormalize($row['name'].' '.implode(' ',$row['tags']));
        if(self::aiQueryProductTerm($text,$rules['electronics_names']))return 'electronics';
        return self::aiQueryProductTerm($text,$rules['food_names'])?'food':null;
    }
    private static function aiQueryMatches(array $row,array $q,string $today,array $rules):bool{
        if($q['scope']==='active'&&$row['archived_at']!==null||$q['scope']==='archived'&&$row['archived_at']===null)return false;
        if(isset($q['ids'])&&!in_array($row['id'],$q['ids'],true))return false;
        if(isset($q['categories'])&&!in_array(self::aiQueryNormalize($row['category']),$q['categories'],true))return false;
        if(isset($q['semantic_group'])&&self::aiQueryGroup($row,$rules)!==$q['semantic_group'])return false;
        if(isset($q['text'])&&$q['text']!==''){
            $text=self::aiQueryNormalize(implode(' ',[$row['name'],$row['category'],$row['location'],$row['brand'],$row['state'],...$row['tags']]));
            foreach(explode(' ',$q['text']) as $word)if(!str_contains($text,$word))return false;
        }
        if(isset($q['location'])){
            $path=array_map('trim',explode('/',self::aiQueryNormalize($row['location'])));
            if(array_slice($path,0,count($q['location']))!==$q['location'])return false;
        }
        foreach(['purchased'=>'purchased_date','due'=>'due_date'] as $key=>$field){
            if(isset($q[$key.'_from'])&&($row[$field]===null||$row[$field]<$q[$key.'_from']))return false;
            if(isset($q[$key.'_to'])&&($row[$field]===null||$row[$field]>$q[$key.'_to']))return false;
        }
        if(isset($q['quantity_min'])&&$row['quantity']<$q['quantity_min']||isset($q['quantity_max'])&&$row['quantity']>$q['quantity_max'])return false;
        if($q['status']==='low_stock')return $row['min_quantity']!==null&&$row['quantity']<=$row['min_quantity'];
        if($q['status']==='expired')return $row['due_date']!==null&&$row['due_date']<$today;
        if($q['status']==='expiring')return $row['due_date']!==null&&$row['due_date']>=$today&&(int)(new DateTimeImmutable($today))->diff(new DateTimeImmutable($row['due_date']))->format('%a')<=$row['reminder_days'];
        return true;
    }
    /** $localDate is a CLI-test clock injection; no request field can set the device date. */
    public function queryAiInventory(array $d,?string $localDate=null):array{
        if(!class_exists(\Normalizer::class)||!function_exists('mb_strtolower'))throw new \RuntimeException('本地PHP缺少intl／mbstring，请升级应用运行环境');
        $this->aiKeys($d,['version','generation','query','page','page_size','revision']);
        if(($d['version']??null)!==1||!array_key_exists('query',$d))throw new InvalidArgumentException('AI 查询版本或条件不正确');
        $q=$this->aiQueryInput($d['query']);
        $page=array_key_exists('page',$d)?$d['page']:1;$size=array_key_exists('page_size',$d)?$d['page_size']:60;
        if(!is_int($page)||$page<1||$page>1000000||!is_int($size)||$size<1||$size>60)throw new InvalidArgumentException('AI 查询分页不正确');
        $expected=$d['generation']??null;
        if(!is_string($expected)||!preg_match('/^[a-f0-9]{32}$/D',$expected))throw new InvalidArgumentException('AI 数据代次不正确，请重新读取');
        if(array_key_exists('revision',$d)&&(!is_string($d['revision'])||!preg_match('/^[a-f0-9]{64}$/D',$d['revision'])))throw new InvalidArgumentException('AI 查询版本指纹不正确');
        $today=$localDate===null?date('Y-m-d'):self::aiQueryDate($localDate);
        $rules=json_decode(file_get_contents(__DIR__.'/ai-query-rules.json'),true,512,JSON_THROW_ON_ERROR);
        return $this->transaction(function()use($q,$d,$page,$size,$expected,$today,$rules){
            $this->aiMember();$generation=$this->localValue('ai:generation');
            if(!is_string($generation)||!hash_equals($generation,$expected))throw new AiActionException('AI_STALE_GENERATION','家庭数据已被替换，请重新检索');
            $revision=$this->revision();
            if(isset($d['revision'])&&!hash_equals($revision,$d['revision']))throw new AiActionException('AI_QUERY_CHANGED','物品数据已变化，请重新检索后再查看下一页');
            $matched=[];
            foreach($this->all('SELECT i.id,i.name,i.category,i.location,i.state,i.brand,i.quantity,i.unit,i.min_quantity,i.due_date,i.purchased_date,i.reminder_days,i.reminder_time,i.tags_json,i.archived_at,p.hash AS photo_hash FROM items i LEFT JOIN item_photos p ON p.item_id=i.id') as $row){
                $row['tags']=json_decode($row['tags_json'],true,512,JSON_THROW_ON_ERROR);unset($row['tags_json']);
                if(!is_array($row['tags'])||!array_is_list($row['tags'])||array_filter($row['tags'],fn($tag)=>!is_string($tag)))throw new \RuntimeException('物品标签数据格式不正确');
                if(self::aiQueryMatches($row,$q,$today,$rules))$matched[]=$row;
            }
            usort($matched,fn($a,$b)=>strcmp($b['purchased_date']??'',$a['purchased_date']??'')?:($b['id']<=>$a['id']));
            $quantities=[];foreach($matched as $row){$unit=$row['unit'];$sum=($quantities[$unit]??0)+$row['quantity'];if(!is_finite((float)$sum))throw new InvalidArgumentException('物品数量汇总超出可表示范围');$quantities[$unit]=$sum;}
            foreach($quantities as &$quantity)$quantity=round($quantity,12);unset($quantity);ksort($quantities,SORT_STRING);
            $summaries=array_map(function($row){unset($row['archived_at'],$row['photo_hash']);return $row;},array_slice($matched,0,50));
            $total=count($matched);$units=(object)$quantities;
            return ['version'=>1,'generation'=>$generation,'revision'=>$revision,'local_date'=>$today,'matched_count'=>$total,'page'=>$page,'page_size'=>$size,'items'=>array_slice($matched,($page-1)*$size,$size),'quantity_by_unit'=>$units,'provider_context'=>['local_date'=>$today,'matched_count'=>$total,'quantity_by_unit'=>$units,'shown_count'=>count($summaries),'truncated'=>$total>count($summaries),'items'=>$summaries]];
        });
    }
}
