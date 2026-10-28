<?php
namespace Household;

use DateTimeImmutable;
use DateTimeZone;
use InvalidArgumentException;
use SimpleXMLElement;
use XMLReader;
use ZipArchive;

/** Reads worksheet values only. Formulas are never executed and ZIP entries are never extracted. */
final class XlsxReader
{
    private const MAX_FILE = 8 * 1024 * 1024;
    private const MAX_ENTRY = 16 * 1024 * 1024;
    private const MAX_EXPANDED = 64 * 1024 * 1024;
    private const MAX_ROWS = 100000;
    private const MAX_CELLS = 1000000;
    private const MAIN_NS = ['http://schemas.openxmlformats.org/spreadsheetml/2006/main', 'http://purl.oclc.org/ooxml/spreadsheetml/main'];
    private ZipArchive $zip;
    private array $entries = [];
    private array $sharedStrings = [];
    private array $dateStyles = [];
    private bool $date1904 = false;
    private int $rowCount = 0;
    private int $cellCount = 0;

    /**
     * @return array<int, array{name:string, rows:array<int, array{row:int, cells:array<int,string>}>, merges:array<int,string>}>
     * Cells retain zero-based column indexes and rows retain Excel's physical row numbers.
     * Headers and explicitly empty rows are retained; absent rows are represented by row-number gaps.
     */
    public static function read(string $path): array
    {
        if (!class_exists(ZipArchive::class) || !class_exists(XMLReader::class) || !function_exists('simplexml_load_string')) {
            throw new InvalidArgumentException('读取 XLSX 需要 PHP 的 zip、XMLReader 和 SimpleXML 扩展');
        }
        if (!is_file($path) || !is_readable($path)) throw new InvalidArgumentException('无法读取 XLSX 文件');
        $size = filesize($path);
        if ($size === false || $size === 0) throw new InvalidArgumentException('XLSX 文件为空');
        if ($size > self::MAX_FILE) throw new InvalidArgumentException('单个 XLSX 文件不能超过 8 MiB');
        $reader = new self();
        $reader->zip = new ZipArchive();
        if ($reader->zip->open($path, ZipArchive::RDONLY | ZipArchive::CHECKCONS) !== true) {
            throw new InvalidArgumentException('XLSX 文件损坏，或不是有效的 Excel 工作簿');
        }
        try {
            $reader->checkArchive();
            return $reader->readWorkbook();
        } finally {
            $reader->zip->close();
        }
    }

    private function checkArchive(): void
    {
        if ($this->zip->numFiles > 10000) throw new InvalidArgumentException('XLSX 内部文件数量过多');
        $expanded = 0;
        for ($index = 0; $index < $this->zip->numFiles; $index++) {
            $entry = $this->zip->statIndex($index);
            if ($entry === false) throw new InvalidArgumentException('XLSX 文件目录损坏');
            $name = $entry['name'];
            if ($name === '' || str_contains($name, "\0") || str_contains($name, '\\') || str_starts_with($name, '/') || preg_match('~(^|/)\.\.?(/|$)~', $name)) {
                throw new InvalidArgumentException('XLSX 包含无效的内部路径');
            }
            if (isset($this->entries[$name])) throw new InvalidArgumentException('XLSX 包含重复的内部文件');
            if (($entry['encryption_method'] ?? 0) !== 0) throw new InvalidArgumentException('请先移除 Excel 文件的密码保护');
            if (!in_array($entry['comp_method'], [ZipArchive::CM_STORE, ZipArchive::CM_DEFLATE], true)) {
                throw new InvalidArgumentException('XLSX 使用了不支持的压缩格式，请用 Excel 另存为 XLSX');
            }
            $expanded += $entry['size'];
            if ($entry['size'] > self::MAX_ENTRY || $expanded > self::MAX_EXPANDED) {
                throw new InvalidArgumentException('XLSX 解压后的内容过大，请拆分文件后导入');
            }
            $this->entries[$name] = $entry;
        }
    }

    private function content(string $name): string
    {
        if (!isset($this->entries[$name])) throw new InvalidArgumentException('XLSX 缺少必要的内部文件');
        $entry = $this->entries[$name];
        $content = $this->zip->getFromName($name, self::MAX_ENTRY + 1);
        if ($content === false || strlen($content) !== $entry['size'] || hash('crc32b', $content) !== sprintf('%08x', $entry['crc'])) {
            throw new InvalidArgumentException('XLSX 内部文件损坏，无法完整读取');
        }
        return $content;
    }

    private function xml(string $content): SimpleXMLElement
    {
        // Disallow document types rather than relying on the host's libxml entity settings.
        if (str_contains($content, "\0") || preg_match('/<!\s*(?:DOCTYPE|ENTITY)\b/i', $content)) {
            throw new InvalidArgumentException('XLSX 包含不支持的 XML 声明');
        }
        $previous = libxml_use_internal_errors(true);
        libxml_clear_errors();
        try {
            $xml = simplexml_load_string($content, SimpleXMLElement::class, LIBXML_NONET | LIBXML_COMPACT);
            if ($xml === false) throw new InvalidArgumentException('XLSX 内部 XML 格式损坏');
            return $xml;
        } finally {
            libxml_clear_errors();
            libxml_use_internal_errors($previous);
        }
    }

    private function relationships(string $path): array
    {
        $xml = $this->xml($this->content($path));
        if ($xml->getName() !== 'Relationships') throw new InvalidArgumentException('XLSX 关联文件格式不正确');
        $result = [];
        foreach ($xml->xpath('./*[local-name()="Relationship"]') as $relationship) {
            $id = (string)$relationship['Id'];
            if ($id === '' || isset($result[$id])) throw new InvalidArgumentException('XLSX 关联文件包含无效标识');
            $result[$id] = ['target'=>(string)$relationship['Target'], 'type'=>(string)$relationship['Type'], 'external'=>(string)$relationship['TargetMode'] === 'External'];
        }
        return $result;
    }

    private function target(string $base, array $relationship): string
    {
        $target = $relationship['target'];
        if ($relationship['external'] || $target === '' || str_contains($target, '\\') || str_contains($target, "\0") || preg_match('/[?#:]|%2f|%5c/i', $target)) {
            throw new InvalidArgumentException('XLSX 的工作表关联无效或指向外部文件');
        }
        $directory = dirname($base);
        $segments = str_starts_with($target, '/') || $directory === '' || $directory === '.' ? [] : explode('/', $directory);
        foreach (explode('/', rawurldecode($target)) as $part) {
            if ($part === '' || $part === '.') continue;
            if ($part === '..') {
                if (!$segments) throw new InvalidArgumentException('XLSX 内部路径超出工作簿范围');
                array_pop($segments);
            } else $segments[] = $part;
        }
        return implode('/', $segments);
    }

    private function readWorkbook(): array
    {
        $workbookPath = null;
        foreach ($this->relationships('_rels/.rels') as $relationship) {
            if (str_ends_with($relationship['type'], '/officeDocument')) {
                if ($workbookPath !== null) throw new InvalidArgumentException('XLSX 包含多个工作簿');
                $workbookPath = $this->target('', $relationship);
            }
        }
        if ($workbookPath === null) throw new InvalidArgumentException('文件不是 XLSX 工作簿，请使用 .xlsx 格式');
        $workbook = $this->xml($this->content($workbookPath));
        if ($workbook->getName() !== 'workbook') throw new InvalidArgumentException('文件不是有效的 XLSX 工作簿');
        $properties = $workbook->xpath('./*[local-name()="workbookPr"]');
        $this->date1904 = isset($properties[0]) && in_array((string)$properties[0]['date1904'], ['1','true'], true);
        $directory = dirname($workbookPath);
        $relationshipsPath = ($directory === '.' ? '' : $directory.'/').'_rels/'.basename($workbookPath).'.rels';
        $relationships = $this->relationships($relationshipsPath);
        foreach ($relationships as $relationship) {
            if (str_ends_with($relationship['type'], '/sharedStrings')) $this->readSharedStrings($this->target($workbookPath, $relationship));
            if (str_ends_with($relationship['type'], '/styles')) $this->readStyles($this->target($workbookPath, $relationship));
        }
        $sheets = $workbook->xpath('./*[local-name()="sheets"]/*[local-name()="sheet"]');
        if (!$sheets) throw new InvalidArgumentException('XLSX 工作簿没有工作表');
        if (count($sheets) > 100) throw new InvalidArgumentException('XLSX 工作表过多，请拆分文件后导入');
        $result = [];
        foreach ($sheets as $sheet) {
            $id = '';
            foreach (['http://schemas.openxmlformats.org/officeDocument/2006/relationships', 'http://purl.oclc.org/ooxml/officeDocument/relationships'] as $namespace) {
                $attributes = $sheet->attributes($namespace);
                if (isset($attributes['id'])) $id = (string)$attributes['id'];
            }
            if (!isset($relationships[$id]) || !str_ends_with($relationships[$id]['type'], '/worksheet')) {
                throw new InvalidArgumentException('XLSX 包含无法读取的工作表，请另存为普通工作表后导入');
            }
            $result[] = ['name'=>(string)$sheet['name'], ...$this->readSheet($this->target($workbookPath, $relationships[$id]))];
        }
        return $result;
    }

    private function readSharedStrings(string $path): void
    {
        $xml = $this->xml($this->content($path));
        if ($xml->getName() !== 'sst') throw new InvalidArgumentException('XLSX 共享文本格式不正确');
        foreach ($xml->xpath('./*[local-name()="si"]') as $string) {
            if (count($this->sharedStrings) >= self::MAX_CELLS) throw new InvalidArgumentException('XLSX 共享文本数量过多');
            $this->sharedStrings[] = $this->textRuns($string);
        }
    }

    private function textRuns(SimpleXMLElement $node): string
    {
        $text = '';
        foreach ($node->xpath('./*[local-name()="t"] | ./*[local-name()="r"]/*[local-name()="t"]') as $part) $text .= (string)$part;
        return $text;
    }

    private function readStyles(string $path): void
    {
        $xml = $this->xml($this->content($path));
        if ($xml->getName() !== 'styleSheet') throw new InvalidArgumentException('XLSX 样式文件格式不正确');
        $custom = [];
        foreach ($xml->xpath('./*[local-name()="numFmts"]/*[local-name()="numFmt"]') as $format) $custom[(int)$format['numFmtId']] = (string)$format['formatCode'];
        foreach ($xml->xpath('./*[local-name()="cellXfs"]/*[local-name()="xf"]') as $index => $format) {
            if ($index >= 10000) throw new InvalidArgumentException('XLSX 单元格样式过多');
            $id = (int)$format['numFmtId'];
            if (isset($custom[$id])) {
                $code = preg_replace('/"(?:[^"]|"")*"|\\\\.|_[^\r\n]|\*[^\r\n]/u', '', $custom[$id]);
                $code = strtolower(preg_replace('/\[(?![hms]+\])[^\]]*\]/i', '', $code));
                if (preg_match('/[ymdhs]/', $code)) $this->dateStyles[$index] = (bool)preg_match('/[hs]|\[m+\]/', $code);
            } elseif (in_array($id, array_merge(range(14,22), range(27,36), range(45,47), range(50,58)), true)) {
                $this->dateStyles[$index] = in_array($id, [18,19,20,21,22,32,33,45,46,47,55,56,58], true);
            }
        }
    }

    private function readSheet(string $path): array
    {
        $content = $this->content($path);
        if (str_contains($content, "\0") || preg_match('/<!\s*(?:DOCTYPE|ENTITY)\b/i', $content)) throw new InvalidArgumentException('XLSX 包含不支持的 XML 声明');
        $previous = libxml_use_internal_errors(true);
        libxml_clear_errors();
        $reader = new XMLReader();
        $rows = [];
        $previousRow = 0;
        $rootSeen = false;
        $merges = [];
        try {
            if (!$reader->XML($content, null, LIBXML_NONET | LIBXML_COMPACT)) throw new InvalidArgumentException('XLSX 工作表 XML 格式损坏');
            while ($reader->read()) {
                if ($reader->nodeType !== XMLReader::ELEMENT) continue;
                if (!$rootSeen) {
                    if ($reader->localName !== 'worksheet' || !in_array($reader->namespaceURI, self::MAIN_NS, true)) throw new InvalidArgumentException('XLSX 工作表格式不正确');
                    $rootSeen = true;
                }
                if (!in_array($reader->namespaceURI, self::MAIN_NS, true)) continue;
                if ($reader->localName === 'mergeCell' && $reader->depth === 2) {
                    if (count($merges) >= 10000) throw new InvalidArgumentException('XLSX 合并单元格数量过多');
                    $merges[] = (string)$reader->getAttribute('ref');
                }
                if ($reader->localName !== 'row' || $reader->depth !== 2) continue;
                if (++$this->rowCount > self::MAX_ROWS) throw new InvalidArgumentException('XLSX 超过 100000 行，请拆分文件后导入');
                $row = $this->xml($reader->readOuterXml());
                $number = isset($row['r']) ? $this->positiveInt((string)$row['r'], 1048576) : $previousRow + 1;
                if ($number <= $previousRow) throw new InvalidArgumentException('XLSX 工作表行号重复或顺序不正确');
                $previousRow = $number;
                $cells = [];
                $column = -1;
                foreach ($row->xpath('./*[local-name()="c"]') as $cell) {
                    if (++$this->cellCount > self::MAX_CELLS) throw new InvalidArgumentException('XLSX 单元格数量过多，请拆分文件后导入');
                    if (isset($cell['r'])) {
                        if (!preg_match('/^([A-Z]{1,3})([1-9][0-9]*)$/', (string)$cell['r'], $reference) || (int)$reference[2] !== $number) throw new InvalidArgumentException('XLSX 单元格位置不正确');
                        $nextColumn = 0;
                        foreach (str_split($reference[1]) as $letter) $nextColumn = $nextColumn * 26 + ord($letter) - 64;
                        $nextColumn--;
                    } else $nextColumn = $column + 1;
                    if ($nextColumn <= $column || $nextColumn >= 16384) throw new InvalidArgumentException('XLSX 单元格列号重复或超出范围');
                    $column = $nextColumn;
                    $cells[$column] = $this->cellValue($cell);
                }
                $rows[] = ['row'=>$number, 'cells'=>$cells];
            }
            if (!$rootSeen || libxml_get_errors()) throw new InvalidArgumentException('XLSX 工作表 XML 格式损坏');
            return ['rows'=>$this->expandMerges($rows, $merges), 'merges'=>$merges];
        } finally {
            $reader->close();
            libxml_clear_errors();
            libxml_use_internal_errors($previous);
        }
    }

    private function expandMerges(array $rows, array $merges): array
    {
        $rowIndexes = [];
        foreach ($rows as $index=>$row) $rowIndexes[$row['row']] = $index;
        $area = 0;
        $occupied = [];
        foreach ($merges as $range) {
            if (!preg_match('/^([A-Z]{1,3})([1-9][0-9]{0,6})(?::([A-Z]{1,3})([1-9][0-9]{0,6}))?$/', $range, $parts)) throw new InvalidArgumentException('XLSX 合并单元格范围不正确');
            $left = $this->columnIndex($parts[1]);
            $right = isset($parts[3]) ? $this->columnIndex($parts[3]) : $left;
            $top = (int)$parts[2];
            $bottom = isset($parts[4]) ? (int)$parts[4] : $top;
            if ($left > $right || $top > $bottom || $bottom > 1048576 || $right >= 16384) throw new InvalidArgumentException('XLSX 合并单元格范围超出限制');
            $area += ($right-$left+1) * ($bottom-$top+1);
            if ($area > self::MAX_CELLS) throw new InvalidArgumentException('XLSX 合并单元格范围过大');
            $anchor = isset($rowIndexes[$top]) ? ($rows[$rowIndexes[$top]]['cells'][$left] ?? '') : '';
            for ($physicalRow=$top; $physicalRow<=$bottom; $physicalRow++) {
                for ($column=$left; $column<=$right; $column++) {
                    $coordinate = $physicalRow.':'.$column;
                    if (isset($occupied[$coordinate])) throw new InvalidArgumentException('XLSX 合并单元格范围重叠');
                    $occupied[$coordinate] = true;
                    if ($anchor === '' || !isset($rowIndexes[$physicalRow])) continue;
                    $index = $rowIndexes[$physicalRow];
                    $existing = $rows[$index]['cells'][$column] ?? '';
                    if ($existing !== '' && $existing !== $anchor) throw new InvalidArgumentException('XLSX 合并单元格中包含冲突数据');
                    if (!array_key_exists($column, $rows[$index]['cells']) && ++$this->cellCount > self::MAX_CELLS) throw new InvalidArgumentException('XLSX 单元格数量过多，请拆分文件后导入');
                    $rows[$index]['cells'][$column] = $anchor;
                }
            }
        }
        foreach ($rows as &$row) ksort($row['cells']);
        unset($row);
        return $rows;
    }

    private function columnIndex(string $letters): int
    {
        $column = 0;
        foreach (str_split($letters) as $letter) $column = $column * 26 + ord($letter) - 64;
        return $column - 1;
    }

    private function positiveInt(string $value, int $maximum): int
    {
        if (!preg_match('/^[1-9][0-9]{0,9}$/', $value) || (int)$value > $maximum) throw new InvalidArgumentException('XLSX 行号或样式索引不正确');
        return (int)$value;
    }

    private function cellValue(SimpleXMLElement $cell): string
    {
        $type = (string)$cell['t'];
        $values = $cell->xpath('./*[local-name()="v"]');
        $formulas = $cell->xpath('./*[local-name()="f"]');
        $value = isset($values[0]) ? (string)$values[0] : '';
        if ($type === 'inlineStr') {
            $inline = $cell->xpath('./*[local-name()="is"]');
            return isset($inline[0]) ? $this->textRuns($inline[0]) : '';
        }
        if ($formulas && !$values) throw new InvalidArgumentException('XLSX 含未保存计算结果的公式，请先用 Excel 打开并保存后再导入');
        if ($type === 's') {
            if (!preg_match('/^[0-9]+$/', $value) || !array_key_exists((int)$value, $this->sharedStrings)) throw new InvalidArgumentException('XLSX 单元格引用的共享文本不存在');
            return $this->sharedStrings[(int)$value];
        }
        if ($type === 'e') throw new InvalidArgumentException('XLSX 含公式错误单元格，请修正后再导入');
        if (!in_array($type, ['', 'n', 'b', 'str', 'd'], true)) throw new InvalidArgumentException('XLSX 含不支持的单元格类型');
        if ($type === 'b' && !in_array($value, ['', '0', '1'], true)) throw new InvalidArgumentException('XLSX 布尔单元格格式不正确');
        if ($type === 'd' && $value !== '') {
            if (!preg_match('/^([0-9]{4})-([0-9]{2})-([0-9]{2})(?:[T ]([0-9]{2}):([0-9]{2}):([0-9]{2})(?:\.[0-9]+)?(?:Z|[+-](?:0[0-9]|1[0-4]):[0-5][0-9])?)?$/', $value, $parts)
                || !checkdate((int)$parts[2], (int)$parts[3], (int)$parts[1])
                || (isset($parts[4]) && ((int)$parts[4] > 23 || (int)$parts[5] > 59 || (int)$parts[6] > 59))) {
                throw new InvalidArgumentException('XLSX 含无效的日期单元格');
            }
            try {
                $date = new DateTimeImmutable($value, new DateTimeZone('UTC'));
                return $date->format(str_contains($value, 'T') || str_contains($value, ' ') ? 'Y-m-d H:i:s' : 'Y-m-d');
            } catch (\Exception) { throw new InvalidArgumentException('XLSX 含无效的日期单元格'); }
        }
        if (($type === '' || $type === 'n') && $value !== '') {
            if (!is_numeric($value)) throw new InvalidArgumentException('XLSX 数字单元格格式不正确');
            $style = 0;
            if (isset($cell['s'])) {
                if (!preg_match('/^[0-9]{1,5}$/', (string)$cell['s'])) throw new InvalidArgumentException('XLSX 单元格样式索引不正确');
                $style = (int)$cell['s'];
            }
            if (array_key_exists($style, $this->dateStyles)) return $this->excelDate((float)$value, $this->dateStyles[$style]);
        }
        return $value;
    }

    private function excelDate(float $serial, bool $hasTime): string
    {
        if (!is_finite($serial) || $serial < 0 || $serial >= ($this->date1904 ? 2957004 : 2958466)) throw new InvalidArgumentException('XLSX 日期超出支持范围');
        $days = (int)floor($serial);
        $seconds = (int)round(($serial - $days) * 86400);
        // Excel's fictitious 1900-02-29 cannot be represented as a real purchase date.
        if (!$this->date1904 && $days === 60) throw new InvalidArgumentException('XLSX 含无效日期 1900-02-29，请修正后再导入');
        $epoch = $this->date1904 ? '1904-01-01' : ($days < 60 ? '1899-12-31' : '1899-12-30');
        $date = (new DateTimeImmutable($epoch, new DateTimeZone('UTC')))->modify('+'.$days.' days')->modify('+'.$seconds.' seconds');
        return $date->format($hasTime || $seconds !== 0 ? 'Y-m-d H:i:s' : 'Y-m-d');
    }
}
