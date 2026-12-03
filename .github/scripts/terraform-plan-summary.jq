# terraform show -json の結果から、変わるリソースを Markdown の表の行にする。
# 出すのは操作とアドレスだけで、change.before や change.after の値は読まない
def cell: if . == null then "" else "`" + gsub("\\|"; "\\|") + "`" end;

def operation:
  .change.actions as $a
  | if $a == ["delete", "create"] or $a == ["create", "delete"] then "replace"
    elif $a == ["no-op"] and .change.importing != null then "import"
    elif $a == ["no-op"] and .previous_address != null then "move"
    else $a | join(",")
    end;

.resource_changes[]?
| select(.change.actions != ["no-op"] or .previous_address != null or .change.importing != null)
| "| \(operation) | \(.address | cell) | \(.previous_address | cell) |"
