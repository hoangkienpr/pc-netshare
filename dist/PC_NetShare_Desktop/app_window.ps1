# Thêm version theo thời gian để trình duyệt không dùng lại JS/cache cũ.
$url = "http://localhost:8080/?v=$(Get-Date -Format yyyyMMddHHmmss)"

# Đợi server HTTP khởi động
Start-Sleep -Milliseconds 700

# Tìm đường dẫn Microsoft Edge hoặc Google Chrome trên Windows
$edgePath = "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe"
$edgePath64 = "${env:ProgramFiles}\Microsoft\Edge\Application\msedge.exe"
$chromePath = "${env:ProgramFiles}\Google\Chrome\Application\chrome.exe"
$chromePath86 = "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe"

$targetBrowser = $null
if (Test-Path $edgePath64) {
    $targetBrowser = $edgePath64
} elseif (Test-Path $edgePath) {
    $targetBrowser = $edgePath
} elseif (Test-Path $chromePath) {
    $targetBrowser = $chromePath
} elseif (Test-Path $chromePath86) {
    $targetBrowser = $chromePath86
}

if ($targetBrowser) {
    # Profile riêng theo lần chạy -> Edge không tái dùng cửa sổ app cũ (vốn giữ URL/cache cũ).
    $profileDir = Join-Path $env:TEMP ("pcnetshare_app_" + (Get-Date -Format yyyyMMddHHmmss))
    Start-Process $targetBrowser -ArgumentList "--app=$url", "--window-size=1250,830", "--user-data-dir=$profileDir"
} else {
    Start-Process $url
}
