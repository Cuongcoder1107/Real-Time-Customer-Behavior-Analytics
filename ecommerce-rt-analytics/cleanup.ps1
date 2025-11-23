Write-Host "--- BUOC 1: DUNG VA XOA TAT CA CONTAINERS, NETWORKS, VOLUMES ---" -ForegroundColor Yellow
# Lệnh 'down -v' sẽ gỡ bỏ container VÀ các volume (ổ đĩa) được Docker tự tạo (anonymous volumes)
docker-compose down -v
Write-Host "Da tat het cac services." -ForegroundColor Green
Write-Host ""

Write-Host "--- BUOC 2: XOA DU LIEU CU TREN O CUNG (HOST VOLUMES) ---" -ForegroundColor Yellow

# Liệt kê tất cả các thư mục storage được mount trong docker-compose.yml
$DirsToClean = @(
    "storage/kafka",
    "storage/redis",
    "storage/mongodb",
    "storage/minio",
    "storage/mlflow",
    "storage/zookeeper" # Thêm vào phòng trường hợp bạn có mount
)

# Lấy đường dẫn thư mục hiện tại nơi script được chạy
$CurrentDir = Get-Location

foreach ($dir in $DirsToClean) {
    # Nối đường dẫn tuyệt đối
    $FullPath = Join-Path $CurrentDir.Path $dir
    
    if (Test-Path $FullPath) {
        Write-Host "Dang xoa noi dung ben trong: $FullPath\*"
        # Lệnh này xóa SẠCH MỌI THỨ bên trong thư mục, nhưng giữ lại thư mục gốc
        Remove-Item -Path (Join-Path $FullPath "*") -Recurse -Force -ErrorAction SilentlyContinue
        Write-Host "  -> Da xoa sach $dir"
    } else {
        Write-Host "Bo qua: Thu muc $dir khong ton tai." -ForegroundColor Gray
    }
}

Write-Host "Da xoa sach toan bo du lieu storage." -ForegroundColor Green
Write-Host ""
Write-Host "--- HOAN TAT RESET ---" -ForegroundColor Cyan
Write-Host "Ban da san sang de build lai!"
Write-Host "Bay gio, hay chay lenh sau de khoi dong lai tu dau:"
Write-Host "docker-compose up -d --build"

# Lệnh chạy file ở terminal 
# .\cleanup.ps1     