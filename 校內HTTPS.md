# 教職員手機與電腦如何連入校內系統

本機操作仍使用 `http://127.0.0.1:8790/`。只有手動執行 `Lan.ps1` 才會另外開啟校內 HTTPS 入口，兩者共用教務資料庫，各自登入。此入口只供指定教職員網段，不會讓家長在家連線。請勿做公網連接埠轉發。

## 教室一體機與教師手機

兩台裝置均使用受信任的校內 HTTPS 入口，分別以同一位任課教師的帳號登入。請只將校方管理的一體機接入獲准的職員網段，學生直接使用「開啟學生簽寫」後的畫面。操作前關閉其他私人頁面，避免在共用瀏覽器儲存教師密碼。此模式限制課序內的操作，無法鎖住整台電腦或手機。

在一體機用測試課次確認觸屏筆跡及相機權限，檢查鏡頭方向和畫面。老師可以在手機核對簽寫進度，再用一體機登入同一節課拍攝。若一體機仍在學生簽寫模式，先按「返回教師端」並輸入密碼。課後請登出所有共用裝置。詳見[課程登記及免拍規則](./README.md#課程登記)。

## 一、在主機完成準備

1. 如果在試排站，先執行 `Stop.cmd`，再執行 `School.cmd` 啟動獨立的正式庫。首次使用在本機瀏覽器建立正式庫管理員。為每名教職員開設個人帳號，任課教師和班主任還要綁定教師或班級。保留本機服務運行。
2. 請資訊人員確認校內 Windows 主機的固定私有 IPv4，以及教職員 Wi-Fi 專用的來源網段。若學生或訪客共用此網段，請先做網絡隔離。可在 PowerShell 查閱位址和[網路設定檔](https://learn.microsoft.com/en-us/powershell/module/netconnection/get-netconnectionprofile?view=windowsserver2025-ps)。啟動檢查只接受 `Private` 和 `DomainAuthenticated`。
3. 準備伺服器 PEM 憑證鏈和配對的 PEM 私鑰。憑證鏈先放伺服器憑證，再放中繼憑證。私鑰需可直接載入，限制 Windows 檔案權限僅供服務帳號與管理人員存取，請存放在同步資料夾及網站目錄之外。手機只需信任簽發憑證的機構，切勿把伺服器私鑰分發到手機。
4. 使用內部 DNS 時，讓校內名稱指向指定 IP，並在憑證的 `Subject Alternative Name`（SAN）列出完整 DNS 名稱。工具要求精確名稱。若直接用 IP，則憑證須有該 IP 類型的 SAN。確認校內裝置已信任完整簽發鏈，遇到憑證警告應停下來檢查。

```powershell
Get-NetIPAddress -AddressFamily IPv4 -AddressState Preferred |
    Select-Object IPAddress,PrefixLength,InterfaceIndex,InterfaceAlias
Get-NetConnectionProfile |
    Select-Object InterfaceIndex,NetworkCategory
```

## 二、先檢查設定

在 `edu-local` 目錄用一般 PowerShell 執行下列命令。範例全部替換成校內實際值。`AllowNet` 接受一個 RFC1918 CIDR，例如 `192.168.30.0/24` 或單一教職員裝置 `192.168.30.45/32`。如果憑證使用 IP，刪除 `HostName` 這一行。

```powershell
$edu = @{
    LanIP    = '192.168.30.10'
    AllowNet = '192.168.30.0/24'
    CertFile = 'C:\EduTLS\fullchain.pem'
    KeyFile  = 'C:\EduTLS\key.pem'
    HostName = 'edu.school.example'
}
.\Lan.ps1 @edu -CheckOnly
```

此命令會檢查本機介面、來源網段、憑證名稱和有效期、私鑰配對，以及 `127.0.0.1:8790` 的服務和管理員初始化狀態。檢查模式不監聽網路，也不會改動防火牆。手機是否信任憑證及網絡是否可達，需在實際裝置驗證。

## 三、限制入站來源並啟動

若機構已統一管理防火牆，請由資訊人員配置。下列範例在管理員 PowerShell 單獨執行，IP 和網段須與前述資料一致。只建立一條 TCP 8791 規則，不開放 8790、資料庫或開發服務。先確認沒有範圍更寬的同類規則，尤其是 Python 全埠允許規則。參見 Microsoft 的 [New-NetFirewallRule 參數](https://learn.microsoft.com/en-us/powershell/module/netsecurity/new-netfirewallrule?view=windowsserver2025-ps)。

```powershell
$rule = @{
    Name = 'EduLocalStaffHttps8791'
    DisplayName = '校內教務 HTTPS 8791'
    Direction = 'Inbound'
    Action = 'Allow'
    Protocol = 'TCP'
    LocalAddress = '192.168.30.10'
    LocalPort = 8791
    RemoteAddress = '192.168.30.0/24'
    Profile = @('Private','Domain')
    EdgeTraversalPolicy = 'Block'
}
New-NetFirewallRule @rule
```

回到第二步的一般 PowerShell 視窗，保留原來的 `$edu` 設定並執行啟動命令。

```powershell
.\Lan.ps1 @edu
```

保持視窗開啟。成功後，用教職員 Wi-Fi 下的手機開啟 `https://edu.school.example:8791/`，改用 IP 憑證時則開啟 `https://192.168.30.10:8791/`。請使用與設定相符的名稱。若 Windows 詢問是否允許 Python 透過防火牆，避免新增不限來源的規則。

## 四、驗收與撤回

- 先用教師帳號測試登入、本人課表、點名及提交實授。再用教務帳號確認待覆核記錄。正式資料請先核對，覆核通過後不能退回。
- 在訪客 Wi-Fi 測試，應無法進入系統。若連線逾時，核對手機 IP、網段、防火牆及無線網絡裝置隔離。若收到 403，檢查裝置來源位址是否符合 `AllowNet`。不要用放寬至全網的方式排錯。
- 在校內服務視窗按 `Ctrl+C` 即停止 8791。本機 8790 仍保留。換網絡、主機 IP 或憑證後請重新執行檢查並啟動。
- 如需完全撤回，在管理員 PowerShell 移除上面建立的具名規則，再確認沒有 8791 監聽。若還要停止本機服務，最後再執行 `Stop.cmd`。參見 Microsoft 的 [Remove-NetFirewallRule 參數](https://learn.microsoft.com/en-us/powershell/module/netsecurity/remove-netfirewallrule?view=windowsserver2025-ps)。

```powershell
Remove-NetFirewallRule -Name 'EduLocalStaffHttps8791'
Get-NetTCPConnection -LocalPort 8791 -State Listen -ErrorAction SilentlyContinue
```
