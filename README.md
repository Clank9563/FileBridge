<p align="center">
  <img src="resources/app.png" width="96" alt="FileBridge 圖示">
</p>

<h1 align="center">FileBridge</h1>

<p align="center">Windows 10/11 桌面文件轉換工具・只開放經實際驗證的轉換</p>

FileBridge 可以在 PDF、Word、Excel、PowerPoint、Markdown、純文字、網頁、CSV 和圖片之間互相轉換。它的原則是**寧可少開放一種轉換，也不讓你拿到一份有錯的文件**：

- 每一種轉換組合都經過實際文件測試才會開放；沒有把握的組合一律不提供。
- 每一份轉換結果都會重新讀取、和原始文件比對內容，檢查沒通過就不交付。
- 原始文件不會被修改或覆蓋；輸出檔名重複時會自動改名。
- 全程在本機處理，不會把文件上傳到任何地方。

<p align="center">
  <a href="https://github.com/Clank9563/FileBridge/releases/latest"><b>⬇ 下載最新版 FileBridge</b></a>
</p>

---

## 目錄

- [下載](#下載)
- [安裝與啟動](#安裝與啟動)
- [使用說明](#使用說明)
  - [步驟 1：新增文件](#步驟-1新增文件)
  - [步驟 2：選擇格式](#步驟-2選擇格式)
  - [步驟 3：轉換與結果](#步驟-3轉換與結果)
  - [只轉一個檔案](#只轉一個檔案)
- [支援的轉換](#支援的轉換)
- [處理上限](#處理上限)
- [常見問題](#常見問題)
- [意見回饋與回報問題](#意見回饋與回報問題)
- [解除安裝](#解除安裝)
- [隱私](#隱私)
- [程式碼簽章政策（Code signing policy）](#程式碼簽章政策code-signing-policy)
- [開發者說明](#開發者說明)
- [授權](#授權)

---

## 下載

到 GitHub 的 [Releases 頁面](https://github.com/Clank9563/FileBridge/releases/latest) 下載最新版的 `FileBridge-版本號-win64.zip`（在頁面下方的 **Assets** 區）。

- 系統需求：Windows 10 或 Windows 11（64 位元）。目前只在 Windows 11 上完整驗證過，Windows 10 尚未實機測試，遇到問題歡迎[回報](#意見回饋與回報問題)。
- 解壓縮後約需 1 GB 的磁碟空間。
- 舊版本可以在 [所有版本](https://github.com/Clank9563/FileBridge/releases) 中找到。

---

## 安裝與啟動

1. 把下載的 zip 檔中的整個 `FileBridge` 資料夾解壓縮到任何位置（桌面、D 槽、Program Files 都可以）。
2. 執行資料夾裡的 `FileBridge.exe`。

不需要另外安裝 Python、Microsoft Office 或 LibreOffice，所需元件都已包含在資料夾內。

> 請保留資料夾的完整結構，不要只把 `FileBridge.exe` 單獨複製出來，否則程式無法啟動。

**第一次執行時出現「Windows 已保護您的電腦」？**
FileBridge 目前沒有數位簽章，從網路下載的程式第一次執行時，Windows SmartScreen 可能會顯示這個警告。確認檔案是從上方的官方 Releases 頁面下載後，按「其他資訊」→「仍要執行」即可，之後就不會再出現。

程式的日誌、轉換紀錄和暫存檔放在 `%LOCALAPPDATA%\FileBridge\`，不會寫進程式資料夾。

---

## 使用說明

FileBridge 分成三個步驟，畫面上方的步驟列會顯示目前在哪一步。

![開始畫面](docs/images/01-start.png)

### 步驟 1：新增文件

![新增文件](docs/images/02-files.png)

1. 把文件拖放到左邊的虛線區域，或按「瀏覽電腦…」選擇文件。一次可以加入多個文件。
2. 加入後，程式會自動檢查每個文件的內容是否完整，並在右邊清單顯示結果：
   - **檢查通過**（綠色）：可以轉換。檔名下方會列出這個文件可以轉成哪些格式。
   - **文件無效**（紅色）：文件損毀、加密或格式不符，下方會說明原因。請按右邊的「×」移除。
3. 要重來可以按「清除文件清單」。
4. 清單裡的文件都通過檢查後，按右下角的「下一步：選擇格式 →」。

> 程式是依照文件的**實際內容**判斷格式，不只看副檔名。例如把 `.pdf` 檔改名成 `.docx`，程式仍會認出它是 PDF。

### 步驟 2：選擇格式

![選擇格式](docs/images/03-format.png)

1. 畫面會列出**清單中所有文件都能轉換**的目標格式：
   - **可用**（綠色標籤）：已通過實際文件測試，可以完整轉換。
   - **有轉換限制**（紫色標籤）：可以轉換，但有些內容無法完整保留（例如版面、字型）。
   - **灰色**：無法轉換，卡片上會寫出原因。
2. 點選要轉換的格式後，左下方會列出這次轉換的**注意事項**。請先看過；按下「開始轉換」即表示已了解這些限制。
3. 右下方的「輸出設定」：
   - **輸出位置**：「與來源相同」會存到原始文件所在的資料夾；「指定資料夾…」可以另外選一個資料夾。
   - **同名檔案**：輸出檔名已經存在時，「自動加上編號」會存成 `檔名 (2).pdf`；「加上轉換時間」會存成 `檔名_20261231-130632.pdf`。兩種方式都**不會覆蓋**任何既有檔案。
   - **完成後開啟輸出資料夾**：勾選後，轉換完成會自動打開輸出資料夾。
4. 按「開始轉換 →」。需要調整文件時，可以按「編輯文件清單」或「← 上一步」回到步驟 1。

### 步驟 3：轉換與結果

![轉換結果](docs/images/04-result.png)

上方會顯示文件數、成功數、失敗數和總耗時，下方每個文件各有一張結果卡片：

- **成功**（綠色）：轉換完成且輸出檔已通過驗證。可以按「開啟文件」或「開啟資料夾」。卡片會列出這次轉換的注意事項。
- **失敗**（紅色）：沒有產生輸出檔。卡片會寫出原因和建議的處理方式。
  - 「查看詳細紀錄」：開啟程式日誌，方便排查。
  - 「回報問題」：開啟 GitHub 回報頁面，見 [意見回饋與回報問題](#意見回饋與回報問題)。

轉換途中可以按「取消」，尚未開始的文件會被取消，原始文件不受影響。

完成後：

- 「← 換個格式再轉一次」：保留同一批文件，回到步驟 2 選別的格式。
- 「轉換新的一批文件」：清空清單，回到步驟 1。

> 失敗通常代表程式偵測到輸出內容會缺漏或錯誤，所以主動停止，而不是程式壞了。以上圖為例，試算表有儲存格文字超出頁面寬度、在 PDF 中會被截斷，程式因此停止，並建議調整欄寬或改轉成 HTML / CSV。

### 只轉一個檔案

如果清單是空的，而你只加入一個檔案，程式檢查通過後會**直接跳到步驟 2**，省去按「下一步」。

![單一檔案](docs/images/05-single-file.png)

---

## 支援的轉換

「可用」表示已通過實際文件測試、可以完整轉換；「有限制」表示可以轉換，但部分內容（版面、字型、樣式等）無法完整保留，選擇格式時畫面會列出具體限制。沒有列出的組合都不提供。

| 來源 | 可用 | 有限制 |
|---|---|---|
| PDF | — | DOCX、MD、TXT、HTML、PNG、JPG、WEBP |
| DOCX | — | PDF、MD、TXT、HTML |
| DOC（舊版 Word） | — | PDF、DOCX、TXT、HTML |
| XLSX | — | PDF、HTML、CSV |
| PPTX | — | PDF、TXT |
| PPT（舊版 PowerPoint） | — | PDF、PPTX |
| MD | — | PDF、DOCX、TXT、HTML |
| TXT | HTML | PDF、DOCX、MD |
| HTML | — | PDF、DOCX、MD、TXT |
| CSV | — | PDF、XLSX、MD、HTML |
| PNG | PDF、WEBP | JPG |
| JPG | PDF、PNG、WEBP | — |
| WEBP | PDF、PNG | JPG |

幾個常見的限制：

- **PDF 轉 Word / 文字**：只擷取 PDF 的文字，版面、圖片和表格結構不會保留。掃描的 PDF 沒有文字層，無法轉換（程式不做文字辨識 OCR）。
- **PDF 轉圖片**：每頁輸出一張 150 DPI 的圖片，多頁 PDF 會放在以檔名命名的資料夾中（`檔名_p001`、`檔名_p002`…）。
- **Office 文件轉 PDF**：由隨附的 LibreOffice 重新排版，字型、分頁與版面可能和 Microsoft Office 略有差異。
- **HTML 轉其他格式**：為了安全，不會載入任何外部資源（網路或本機圖片、外部樣式表、指令碼）。
- **圖片轉 JPG**：JPG 不支援透明，透明區域會填成白色。
- **CSV 轉 XLSX**：前導零、超長數字、日期等會保留為文字；以 `=`、`+`、`@` 開頭的內容保留為文字，不會被當成公式執行。

---

## 處理上限

為了避免異常文件拖垮程式，超過以下上限的文件會被拒絕：

| 項目 | 上限 |
|---|---|
| 單一檔案大小 | 500 MB |
| 純文字類（MD / TXT / HTML / CSV） | 50 MB |
| PDF 頁數 | 5,000 頁 |
| 圖片尺寸 | 約 1 億像素（例如 10000 × 10000） |
| 單次 Office 轉換時間 | 120 秒 |

---

## 常見問題

**為什麼某個格式是灰色、不能選？**
灰色卡片下方會寫出原因。常見原因有：轉換結果無法保證正確（例如試算表轉純文字會失去欄位結構）、需要文字辨識（圖片轉文字）、或來源和目標是同一種格式。一次加入多個文件時，只會列出**所有文件**都能轉換的格式；把不同類型的文件分批轉換，可以看到更多選項。

**為什麼轉換「失敗」？**
大多是程式檢查發現輸出內容會缺漏或錯誤（例如文字被截斷、亂碼），因此主動停止。卡片上的「原因」和「建議」會說明怎麼處理。

**原始文件會被改到嗎？**
不會。程式只讀取原始文件，輸出永遠是另一個新檔案，檔名重複時會自動改名，不會覆蓋任何既有檔案。

**加密或有密碼的文件可以轉嗎？**
不行。請先在原本的程式中移除密碼再轉換。

**文件會被上傳嗎？**
不會。所有轉換都在你的電腦上完成。

---

## 意見回饋與回報問題

- 右上角的「💬 意見回饋」：提出建議或問題。
- 失敗卡片上的「回報問題」：回報某次轉換失敗。

兩個按鈕都會用瀏覽器開啟 [GitHub Issues](https://github.com/Clank9563/FileBridge/issues) 的新增頁面，並預先填好程式版本、作業系統、轉換格式與錯誤代碼。**檔名、檔案路徑和文件內容不會自動附上**，請自行決定要補充哪些資訊。送出前需要登入 GitHub 帳號。

---

## 解除安裝

FileBridge 不需要安裝，也不會寫入登錄檔。要移除時：

1. 刪除整個 `FileBridge` 資料夾。
2. 刪除 `%LOCALAPPDATA%\FileBridge` 資料夾（日誌、轉換紀錄與暫存檔）。可以在檔案總管的網址列輸入 `%LOCALAPPDATA%` 找到它。

轉換產生的輸出檔是你的文件，不會被刪除。

---

## 隱私

> This program will not transfer any information to other networked systems unless specifically requested by the user or the person installing or operating it.

FileBridge 不會把任何資訊傳送到網路上，除非使用者主動要求：

- 所有轉換都在本機完成，文件不會上傳。
- 沒有使用統計、當機回報或自動更新等會連網的功能。
- 只有在你按下「意見回饋」或「回報問題」時，才會用瀏覽器開啟 GitHub 的回報頁面；內容由你確認後自行送出，檔名、檔案路徑與文件內容不會自動附上。
- 隨附的 LibreOffice 以無介面模式執行，並設定封鎖文件中的外部連結與巨集；安全測試會確認轉換時不會下載文件裡連結的外部資源。

---

## 程式碼簽章政策（Code signing policy）

FileBridge 已申請 SignPath Foundation 的免費開源程式碼簽章，**目前審核中**；核准前發佈的版本沒有數位簽章。核准後的版本適用以下政策：

Free code signing provided by [SignPath.io](https://about.signpath.io), certificate by [SignPath Foundation](https://signpath.org)

- 簽署的 `FileBridge.exe` 一律由 GitHub Actions 從本專案的原始碼自動建置（[`.github/workflows/release.yml`](.github/workflows/release.yml)），建置過程會執行全部測試、exe 自我測試與發佈驗證。
- 每次發佈都要經過核准者人工核准才會簽署。
- 隨附的 LibreOffice 為 The Document Foundation 官方發佈的版本（下載後驗證 SHA-256，未修改），沿用其官方簽章。

團隊角色：

- Committers and reviewers：[Clank9563](https://github.com/Clank9563)
- Approvers：[Clank9563](https://github.com/Clank9563)

---

## 開發者說明

### 開發環境建立

> 請勿使用 Anaconda 的 Python 建立 venv：其內建的舊版 MSVC runtime（msvcp140.dll 14.42）會導致 PySide6 6.12 的 QtCore 無法載入。

```powershell
uv venv --python 3.12 --managed-python .venv
uv pip install --python .venv\Scripts\python.exe -e ".[dev]"
.\.venv\Scripts\python.exe scripts\prepare_libreoffice.py   # 下載並驗證隨附的 LibreOffice
.\.venv\Scripts\python.exe main.py                           # 環境檢查
.\.venv\Scripts\python.exe main.py --selftest                # 函式庫實際運作自我測試
.\.venv\Scripts\python.exe -m pytest                         # 測試
```

### 測試

共 845 個測試（unit 200、integration 553、security 66、gui 26），會用真實的 LibreOffice 與真實文件實際轉換，再重新解析輸出比對內容，全部跑完約 27 分鐘。

- 一次跑完全部測試佔用的記憶體較多，記憶體不足時可以依資料夾分批執行，例如 `pytest tests\unit tests\security tests\gui`、`pytest tests\integration`。
- 測試用的 PDF 樣本由 `tests\fixtures\pdf_tools.py` 以 reportlab 產生，輸出以 pypdf 讀回檢查。兩者都和產品使用的 PDFium 是不同的程式，避免同一個錯誤被自己驗證通過。
- 測試需要 Windows 內建字型（微軟雅黑、Malgun Gothic、Segoe UI Emoji、Arial）來產生含中日韓文字與 emoji 的 PDF 樣本。

### 建置 exe

```powershell
.\.venv\Scripts\python.exe scripts\build_exe.py
```

輸出 `dist\FileBridge\`（onedir）。腳本會在建好的 exe 上執行 `--selftest`，失敗則回傳非零。

發佈前再執行發佈驗證（約 2 分鐘）：

```powershell
.\.venv\Scripts\python.exe scripts\verify_release.py
```

它會把發佈資料夾複製到含中文與空白的路徑，在不含 Python 的環境下執行自我測試；並將程式資料夾設為不可寫入（模擬安裝在 Program Files），再執行一次自我測試、啟動主視窗，最後確認程式資料夾沒有任何檔案被改動。

發佈資料夾結構：

```
FileBridge/
├── FileBridge.exe
├── _internal/          # Python 執行環境與套件
├── LibreOffice/        # 隨附 LibreOffice 25.8.7（MPL 2.0，授權文件保留於其中）
├── licenses/           # 其他隨附元件的授權文件（建置時由套件 metadata 收集）
└── THIRD_PARTY_NOTICES.txt
```

### 發佈新版本

正式發佈的版本一律由 GitHub Actions 建置（[`.github/workflows/release.yml`](.github/workflows/release.yml)），不要上傳在自己電腦上建置的 exe，否則無法通過 SignPath 的來源驗證。

1. 修改版本號：`pyproject.toml` 的 `version` 與 `src\universal_converter\config\paths.py` 的 `APP_VERSION`（兩者必須相同）。
2. 推送對應的標籤，例如 `git tag v0.1.1` → `git push origin v0.1.1`。
3. GitHub Actions 會依序：確認標籤與 `APP_VERSION` 一致 → 下載並驗證 LibreOffice → 執行全部測試 → 建置 exe 並自我測試 → 發佈驗證 → 送 SignPath 簽章（需要在 SignPath 上人工核准）→ 壓縮成 `FileBridge-版本號-win64.zip` → 建立 Release 草稿。
4. 到 GitHub 的 Releases 頁面確認草稿內容後，按「Publish release」公開。README 的下載連結指向 `releases/latest`，會自動導向最新的版本。

SignPath 的設定（在 GitHub 專案的 Settings → Secrets and variables → Actions）：變數 `SIGNPATH_ORGANIZATION_ID`、密鑰 `SIGNPATH_API_TOKEN`。沒有設定時會略過簽章，發佈未簽章的版本。

其他腳本：

- `scripts\capability_report.py`：從程式碼產生轉換能力矩陣（Markdown），確保文件與實際白名單一致。
- `scripts\make_icon.py`：重新產生 `resources\app.ico` 與 `app.png`。

版本號在 `pyproject.toml` 與 `src\universal_converter\config\paths.py` 的 `APP_VERSION` 各有一份，改版時需同步修改；exe 的版本資訊（檔案內容 → 詳細資料）由 `udc.spec` 讀取 `APP_VERSION` 產生。

### 使用的元件與授權

隨附在程式中的元件：

| 元件 | 用途 | 授權 |
|---|---|---|
| PySide6（Qt 6） | 視窗介面 | LGPL-3.0（以獨立 DLL 隨附，使用者可自行替換） |
| LibreOffice 25.8.7 | Office 文件、Markdown、HTML 轉 PDF 等排版轉換 | MPL-2.0（未修改，以獨立程式呼叫） |
| pypdfium2（PDFium） | PDF 開啟、渲染、擷取文字、圖片轉 PDF | BSD-3-Clause／Apache-2.0 |
| pypdf | PDF 結構檢查 | BSD-3-Clause |
| python-docx、openpyxl、python-pptx | 讀寫 DOCX、XLSX、PPTX | MIT |
| Pillow | 圖片處理 | MIT-CMU |
| Markdown | Markdown 解析 | BSD-3-Clause |
| beautifulsoup4 | HTML 解析與安全清理 | MIT |
| olefile | 辨識 DOC／PPT 與加密的 Office 文件 | BSD-2-Clause |

只在開發與測試時使用、不會打包進程式的工具：

| 工具 | 用途 | 授權 |
|---|---|---|
| reportlab | 產生測試用 PDF 樣本 | BSD |
| pytest、pytest-qt | 測試 | MIT |
| PyInstaller | 打包 exe | GPL-2.0，附例外條款：允許打包出來的程式採用任何授權發佈 |

隨附元件都可以免費商用；散布時需保留 `licenses/` 與 `THIRD_PARTY_NOTICES.txt`。所有元件都是開源授權，程式與開發環境都沒有使用 AGPL 授權的套件。

### LibreOffice

隨附可攜版由 `scripts/prepare_libreoffice.py` 產生：下載官方 MSI、驗證 SHA-256、`msiexec /a` 管理員解壓（不安裝至系統），並移除轉換用不到的元件（非英文字典、Java 擴充、非中文介面翻譯）。

搜尋順序：`UDC_SOFFICE` 環境變數 → 隨附版本 → PATH → `C:\Program Files\LibreOffice`。找不到時，相關轉換一律為 DISABLED。

---

## 授權

FileBridge 以 [Apache License 2.0](LICENSE) 授權：可以自由使用、修改與散布（包括商業用途），散布時需保留授權與版權聲明。隨附的第三方元件依各自的授權散布，見[使用的元件與授權](#使用的元件與授權)與發佈資料夾中的 `licenses/`、`THIRD_PARTY_NOTICES.txt`。
