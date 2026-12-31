# 執行一個建置指令並照常顯示輸出；失敗時把最後 30 行輸出放進建置摘要（Annotations），
# 不必下載完整日誌就能看到錯誤原因。
# 用法：pwsh .github/ci-run.ps1 <程式> <參數...>
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8   # Python 以 UTF-8 輸出（PYTHONUTF8=1）
$log = New-TemporaryFile
$exe, $rest = $args   # 不宣告 param，所有參數（含 -m、-q）原封不動收進 $args
& $exe @rest 2>&1 | ForEach-Object { "$_" } | Tee-Object -FilePath $log
$code = $LASTEXITCODE
if ($code -ne 0) {
    # 建置摘要的訊息以 %0A 表示換行，% 本身要先跳脫
    $tail = (Get-Content $log -Tail 30 -Encoding utf8 | ForEach-Object { $_.Replace('%', '%25') }) -join '%0A'
    Write-Output "::error title=Step failed (exit $code)::$tail"
}
exit $code
