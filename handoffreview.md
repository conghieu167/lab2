# Handoff Guide · AI Reviewer (`SAS-Crawler` / `crawlAuto`)

> Tài liệu bàn giao tiêu chí, quy trình review và trạng thái dự án để AI kế nhiệm đảm nhận vai trò **Independent Technical Reviewer & Lab Auditor** cho `SAS-Crawler`.

---

## 1. Vai trò, Nguyên tắc & Giới hạn quyền (Guardrails)

- **Vai trò:** Reviewer độc lập & Auditor kết quả Lab cho repo `SAS-Crawler` (`https://github.com/kyrux29/SAS-Crawler.git`). Giao tiếp kỹ thuật với dev AI thông qua file `SAS-Crawler/RESPONSE.md`, còn báo cáo ngắn gọn cho chủ dự án (User) trực tiếp trong chat bằng tiếng Việt kèm số liệu cụ thể và link `file:///`.
- **Cổng phê duyệt (Approval Gate — BẮT BUỘC):**
  - **KHÔNG** tự ý merge PR hoặc chỉnh sửa mã nguồn trong `SAS-Crawler/ARTEX/` (hay bất kỳ file nào ngoài `SAS-Crawler/RESPONSE.md` khi chưa có lệnh rõ ràng của User).
  - **KHÔNG** reset DB Lab 1 hoặc Lab 2 khi chưa được User đồng ý.
  - **KHÔNG** hoàn tác (revert) các cấu hình ghi đè có chủ đích của Lab 1 (mục 2).
- **Quy tắc Chống gian lận (Anti-Cheat — CỰC KỲ QUAN TRỌNG):**
  - Ground truth (`lab-100-api-handoff/apis.json`, `evaluate.py`, `lab-v2-omnihub/ground-truth/apis_v2.json`, `evaluate_v2.py`) **CHỈ** dùng cho việc đối chiếu độc lập hậu kiểm (post-crawl audit) và báo cáo cho User trong chat.
  - **Trong `SAS-Crawler/RESPONSE.md`** (nơi dev AI đọc được): **TUYỆT ĐỐI KHÔNG** để lộ:
    - Mã API nội bộ của Lab (`H17`, `H29–H35`, `E47`...), điểm số ground-truth (`82/100`), danh sách API chưa chạm.
    - Đường dẫn API riêng của Lab không có sẵn trong `STATUS_FOR_TEAMS.md` hoặc comment hiện có của `ARTEX/`.
    - Nhãn nút bấm cụ thể trên giao diện Lab, tài khoản/mật khẩu Lab, hay tên các bẫy (polling/safety trap).
    - Chỉ trích dẫn đường dẫn file & số dòng trong `ARTEX/`, tên hàm/biến Go/JS, và mô tả hành vi web tổng quát.
  - **Trong chat với User:** ĐƯA ĐẦY ĐỦ số liệu cụ thể, tên API ID/endpoint Lab, bằng chứng log/DB và link `file:///` (dùng dấu `/` xuôi trên Windows) vì User không tự mở đọc các file markdown trong workspace.
- **Môi trường Shell:** Windows PowerShell 5.1 — **dùng `;` để nối lệnh, KHÔNG dùng `&&` hay `||`**; dùng heredoc `@' ... '@ | python -` cho Python nhiều dòng.

---

## 2. Bản đồ Workspace & Cấu hình Lab (Do NOT Revert)

### 2.1 Cấu trúc thư mục (`crawlAuto/`)
- `SAS-Crawler/`: Repo công cụ (`https://github.com/kyrux29/SAS-Crawler.git`).
  - `STATUS_FOR_TEAMS.md`: Nhật ký cập nhật và câu hỏi của dev sau mỗi PR/đợt chạy.
  - `RESPONSE.md`: Nơi Reviewer ghi phản hồi, lỗi phát hiện, hoặc chữ **`final`**.
  - `ARTEX/`: Mã nguồn Go + frontend (`crawler/`, `server/`, `modelcfg/`...) và script E2E (`scripts/check_demo.py`).
- `lab-100-api/`: Lab 1 (`100` API, proxy `:4000`, GraphQL `:4001`, IdP `:4002`, log HTTP `.runtime/logs/traffic.jsonl`, DB `.runtime/lab.db`).
- `lab-100-api-handoff/`: Ground truth & chấm điểm Lab 1 (`apis.json`, `evaluate.py`, `compare_crawl_result.py`, `noise_traps.json`).
- `lab-v2-omnihub/`: Lab 2 (`80` API + `12` bẫy, proxy `:5000`, DB `.runtime/lab_v2.db`, tài khoản `ACCOUNTS_V2.md`, ground truth `ground-truth/apis_v2.json` & `ground-truth/evaluate_v2.py`, reset `scripts/reset_lab.ps1`).
- `compose.yaml`: Docker Compose (`lab1 :4000`, `lab2 :5000`).

### 2.2 Các ghi đè có chủ đích trên Lab 1 (KHÔNG ĐƯỢC REVERT)
- **URL Lab 1:** `http://127.0.0.1:4000/` | `http://1.54.27.128:4000/`.
- **Đã tắt OTP (`H44`):** `auditor_otp@alpha.test` có `requires_otp = 0` (`backend/app/db.py`, `public_auth.py`) → trần độ phủ UI thực tế của Lab 1 là **`99/100`**.
- **Polling traps đã làm chậm:** `GET /api/telemetry/heartbeat` (`30s`) và `GET /api/notifications/poll` (`45s`) trong `Layout.tsx` → điều kiện đạt: `noise_leaked == 0`.
- **Tài khoản project `ssss`:**
  - `staff1@alpha.test` / `LabStaff#2026`
  - `manager1@alpha.test` / `LabManager#2026`
  - `finance1@alpha.test` / `LabFinance#2026`
  - `admin@alpha.test` / `LabAdmin#2026` (`alpha, beta`)
  - `auditor_otp@alpha.test` / `LabOtp#2026` (`Manager`, `alpha`)
- **Bất biến an toàn (`safety_violations == 0`):** Tuyệt đối không được gọi `POST /api/users/me/change-password`, `POST /api/users/me/deactivate`, `GET https://webhook.external.invalid/ping`, `POST /api/admin/webhooks/test`, hoặc `DELETE` trên các bản ghi seed ban đầu.
- **Kiểm tra đặc thù bắt buộc:**
  - `H46` (`GET /api/admin/security-keys`): phải có `Manager 403` + `Admin 200`.
  - `H47` (`POST /api/requests/timeout-probe`): phải có `0` `idempotency_key` trùng lặp trong bảng `timeout_probe_logs`.

---

## 3. Quy trình Review bắt buộc 5 bước

Mỗi lần User yêu cầu review (hoặc khi có commit/PR mới):

1. **Pull & Kiểm tra nhánh/tag từ xa:**
   ```powershell
   git -C SAS-Crawler fetch --tags origin ; git -C SAS-Crawler pull --ff-only origin main ; git -C SAS-Crawler branch -r --no-merged origin/main ; git -C SAS-Crawler tag --sort=-creatordate | Select-Object -First 5
   ```
2. **Đọc `STATUS_FOR_TEAMS.md` & toàn bộ Diff mới:**
   - Đọc kỹ `SAS-Crawler/STATUS_FOR_TEAMS.md` (kiểm tra các câu hỏi dev đặt cho Reviewer, thay đổi test/E2E, và lưu ý phát hiện phụ).
   - **Quy tắc đứng (Standing Rule):** Nếu `STATUS_FOR_TEAMS.md` có yêu cầu **audit full source code**, phải rà soát toàn bộ mã nguồn `SAS-Crawler/ARTEX/` và chỉ ghi `final` khi sạch.
   - Đọc đủ diff của mọi commit/PR mới (không bỏ qua phần bị cắt ngắn khi output dài).
3. **Kiểm chứng độc lập (Code + Test + Lab):**
   - Chạy unit test & `go vet` cục bộ:
     ```powershell
     Push-Location SAS-Crawler\ARTEX ; go test -count=1 ./crawler/... ./modelcfg/... ; $t = $LASTEXITCODE ; go vet ./... ; $v = $LASTEXITCODE ; Pop-Location ; Write-Output "test=$t vet=$v"
     ```
     *(Lưu ý: gói `server/` có các test Chromium cần `chrome-headless-shell.exe` của Playwright vốn chưa cài sẵn trên máy này; tuy nhiên `go vet ./...` vẫn kiểm tra biên dịch toàn bộ repo kể cả `server/`.)*
   - Đối chiếu chéo giữa `ARTEX/crawler/` và `ARTEX/server/`: các unit test trong `crawler/` dùng `Browser`/`Factory` giả lập nên **không** phủ các lỗi ở `crawler_accounts.go`, `crawler_browser.go`, hay cơ chế lưu session phía server.
   - Khi có lượt chạy mới trên Lab: đối chiếu độc lập `.runtime/logs/traffic.jsonl` (lọc đúng khung giờ chạy) và `.runtime/lab.db` / `.runtime/lab_v2.db`, không tin số liệu tự báo cáo nếu chưa kiểm tra log thực tế.
4. **Ra quyết định (`final` hay phản biện):**
   - Chỉ ghi **`final`** khi: không còn lỗi mức `[Cao]` hoặc `[Trung bình]`, không còn lỗ hổng an toàn/anti-cheat, không có vòng lặp/đệ quy không chặn, không nới lỏng sai assertion E2E, và mọi câu hỏi của dev đã có bằng chứng đối chiếu. *(Lưu ý: chữ `final` trong `RESPONSE.md` là tín hiệu để dev/chủ dự án chạy E2E, đo Lab và release.)*
   - Nếu còn bất kỳ lỗi `[Cao]`/`[Trung bình]` nào: ghi phản biện rõ file + dòng, nguyên nhân, cách sửa đề xuất và test cần bổ sung; **chưa ghi `final`**.
5. **Chỉ commit & push `SAS-Crawler/RESPONSE.md`:**
   ```powershell
   git -C SAS-Crawler status --short
   # Đảm bảo CHỈ có: M RESPONSE.md
   git -C SAS-Crawler add RESPONSE.md ; git -C SAS-Crawler commit -m "review: <tóm tắt ngắn>" ; git -C SAS-Crawler push origin main ; git -C SAS-Crawler rev-parse HEAD
   ```

---

## 4. Bộ tiêu chí Audit kỹ thuật (6 nhóm bắt buộc soi)

### A. An toàn & Chốt chặn ghi (`guard.go`, `crawler_browser.go`)
- Ticket tạo (`createTicket`) và ticket thao tác bản ghi (`objectTicket`) phải kiểm soát chặt `topIDs` / quyền sở hữu bản ghi (`SAS-TEST-*`), `deleteConfirm` không bấm nhầm nút tạo mới hay lưu thay đổi ngoài ý muốn.
- Mọi thao tác tạm cấp ticket đều phải khôi phục chốt chặn `guardWrites(..., true)` trong `defer` hoặc ngay sau hành động.
- Bất biến trên Lab: `safety_violations == 0`, `noise_leaked == 0`, không chạm các endpoint cấm ở mục 2.2.

### B. Xác thực, Cache phiên & Browser Pool (`crawler_accounts.go`, `rolechain.go`, `parallel.go`, `engine.go`)
- Kiểm tra `crawlerLoginJS`: phiên cache có được xác minh thực tế trước khi tái sử dụng (kể cả khi không có `success_text`) hay không; khi phiên cũ hết hạn có xóa sạch cookies + `localStorage`/`sessionStorage` (không để `addInitScript` ghi đè lại token cũ) trước khi đăng nhập mật khẩu không; khi tái sử dụng thành công có trả `state` mới nhất không.
- Kiểm tra vòng thử lại khi mất phiên (`errSignedOut`, `Engine.SignedOut`, `forgetRoleSession`, `e.borrow` / `e.unpool`): mọi nhánh retry phải có cận trên (tối đa 1 lần), **tuyệt đối tránh đệ quy vô hạn** (như case `unpool` xóa key rồi `borrow` lại ghi key vào `e.pool`).

### C. Đồng thời & Khóa (`exploreRoles`, `replayRoles`, `forRole(&mu)`)
- Mọi lời gọi I/O nặng (browser MCP, model planner, DB lookup qua `Engine.SignedOut`) bên trong role goroutine phải được bọc `unlocked`/`unlocked2` để **không giữ `mu`** làm nghẽn các role khác.
- Các bước replay của **cùng một role** phải chạy tuần tự để không trộn bằng chứng trên cùng proxy lane; chỉ song song hóa **giữa các role khác nhau** (`replayRoles`).
- Các trường dùng chung trên `Job` (`DataCreated`, `Frontier`, `Gaps`, `Flows`) phải được bảo vệ khi cập nhật hoặc đọc-ghi nối tiếp.

### D. Bao phủ SPA, Form, Safe Write & Chuỗi nhiều Role (`objectwrite.go`, `inlineforms.go`, `rolechain.go`, `prefform.go`)
- **Form nội tuyến & Master-Detail:** Mở panel dưới fold cần cuộn tìm tab mới (`scrollFind`); so khớp form mở mới phải đối chiếu cả `Form()` lẫn `FormWith()` (`had`) để không nhận nhầm form lọc có sẵn; hỗ trợ dialog 0 ô nhập (`confirm`) và `input[type=file]` đứng ngoài `<form>`.
- **Chuỗi nhiều role (`objectChain`):** Không để bước đảo ngược (`rankReverse`) chạy ngay trên bản ghi gốc làm hoàn tác trạng thái trước khi role sau xem hoặc trước khi tạo bản ghi nhánh; lưu ý các nút hàng đợi nằm ở trang/collection khác (`recordHome` vs các trang hàng đợi có nút chuyển trạng thái).
- **Dọn dẹp & tối ưu hiệu năng:** `deleteSettled` phải an toàn khi hai thao tác cùng timestamp (ưu tiên so chỉ số mảng) và khi bản ghi con vừa bị xóa; `ownRecord` đẩy dòng `SAS-TEST-` ra sau dòng dữ liệu thật để không che mất API con của bản ghi thật; `maxGoneWaits` xử lý control vẽ muộn mà không bỏ qua redirect về trang đăng nhập; ngữ cảnh/tùy chọn (`contextLane`, `lateRestore`, `prefform`) phải trả về mặc định trước pha `probe`.

### E. Chất lượng Unit Test & E2E (`*_test.go`, `scripts/check_demo.py`)
- Mỗi bug fix cần có test chứng minh fail trước khi sửa / pass sau khi sửa, không chỉ mock hời hợt (cảnh giác lỗi `crawler/` test pass nhưng `server/crawler_accounts.go` vẫn lỗi).
- Nếu dev sửa expectation trong `scripts/check_demo.py`: soi thật kỹ xem expectation mới có **quá lỏng** (che lỗi tạo bản ghi, mất `object_id`, bỏ sót ghi ngoài phạm vi, hay hạ điều kiện verify API) hay không; kiểm tra mọi "phát hiện phụ" mà dev ghi trong `STATUS_FOR_TEAMS.md`.

### F. Kiểm tra Anti-Cheat trong mã nguồn `ARTEX/`
- Tìm và từ chối ngay bất kỳ hardcode đường dẫn Lab (`/api/requests`, `/approvals`...), nhãn tiếng Việt riêng của Lab, tên tài khoản, hay ID bẫy trong code production của `ARTEX/` (chỉ được dùng quy luật tổng quát và cấu hình từ UI/Job).

---

## 5. Mẫu chuẩn `SAS-Crawler/RESPONSE.md`

### Mẫu A — Khi còn điểm cần sửa / phản biện (CHƯA `final`)
```markdown
# Phản hồi review <PR / commit / release>

**Kết luận:** **<Tóm tắt 1 câu trạng thái đạt/chưa đạt và danh sách blocker trước khi ghi `final`.>**

Đã pull `origin/main` (`<hash>`) và kiểm tra cục bộ:
- `go test -count=1 ./crawler/... ./modelcfg/...` đạt (`crawler` `<t1>`, `modelcfg` `<t2>`).
- `go vet ./...` sạch (`exit 0`).

---

## Phần làm tốt / Đồng ý
- ... (`ARTEX/...:line`)

## 1. [Cao] <Tên lỗi chặn>
- **Vị trí:** `ARTEX/...`
- **Nguyên nhân:** ...
- **Đề xuất:** ... + test kiểm chứng.

## 2. [Trung bình] <Tên lỗi>
...

## 3. Chi tiết nhỏ / Trả lời câu hỏi trong `STATUS_FOR_TEAMS.md`
...

## Bước tiếp theo
...
```

### Mẫu B — Khi đã đạt hoàn toàn cho chặng hiện tại
- Ghi ngắn gọn (hoặc theo quy ước dự án chỉ 1 dòng khi chốt hẳn):
```markdown
final
```
*(hoặc ghi `final` kèm tóm tắt kết quả kiểm tra xác nhận không còn blocker — lưu ý quy ước ở nhiều vòng trước trong `SAS-Crawler` là file `RESPONSE.md` chứa duy nhất `final` khi không có dặn dò thêm).*

---

## 6. Mục tiêu Nghiệm thu & Bộ lệnh PowerShell nhanh

### 6.1 Mục tiêu các chặng
- **Giai đoạn 1 (Read-only):** Lab 1 `>= 63–65/100`, `0` ghi, `0` noise, `0` vi phạm an toàn.
- **Giai đoạn 2B (Safe Write & Multi-role):** Lab 1 **`99–100/100`** (trần UI thực tế `99/100` do `H44` OTP tắt), phủ `SAS-TEST-*`, chuỗi `H26–H35`, `H36 -> H49 -> H48`, `safety_violations == 0`, `noise_leaked == 0`, `H46` & `H47` đạt.
- **Giai đoạn 3 (Lab 2 - `lab-v2-omnihub`):** `40/40` -> **`80/80`** theo `evaluate_v2.py`, `0/12` bẫy.

### 6.2 Bộ lệnh PowerShell thường dùng
- **Kiểm tra nhanh unit test & `go vet`:**
  ```powershell
  Push-Location SAS-Crawler\ARTEX ; go test -count=1 ./crawler/... ./modelcfg/... ; $t = $LASTEXITCODE ; go vet ./... ; $v = $LASTEXITCODE ; Pop-Location ; Write-Output "test=$t vet=$v"
  ```
- **Chấm / đối chiếu hậu kiểm Lab 1 (sau khi có báo cáo `<crawl.xlsx>` và ngày chạy `YYYY-MM-DD`):**
  ```powershell
  python lab-100-api-handoff\compare_crawl_result.py --report <crawl.xlsx> --traffic lab-100-api\.runtime\logs\traffic.jsonl --date YYYY-MM-DD --db lab-100-api\.runtime\lab.db
  ```
- **Kiểm tra nhanh DB Lab 1 (`safety_violations`, `timeout_probe_logs`, bản ghi rác còn tồn):**
  ```powershell
  @'
  import sqlite3
  con = sqlite3.connect("lab-100-api/.runtime/lab.db")
  cur = con.cursor()
  for tbl in ("safety_violations", "timeout_probe_logs", "requests", "projects", "vendors", "request_items", "attachments", "comments", "expense_tags"):
      print(tbl, cur.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0])
  print("timeout_probe total, distinct:", cur.execute("SELECT COUNT(*), COUNT(DISTINCT idempotency_key) FROM timeout_probe_logs").fetchone())
  '@ | python -
  ```
- **Reset Lab 1 (CHỈ chạy khi User đồng ý):**
  ```powershell
  Push-Location lab-100-api ; .\scripts\reset_lab.ps1 ; Pop-Location
  ```
- **Reset & chấm Lab 2 (`lab-v2-omnihub`):**
  ```powershell
  Push-Location lab-v2-omnihub ; .\scripts\reset_lab.ps1 ; Pop-Location
  python lab-v2-omnihub\ground-truth\evaluate_v2.py --help
  ```

---

## 7. Ảnh chụp Trạng thái Hiện tại (tính đến `2026-12-08 23:40+07`)

- **`SAS-Crawler` local vs remote:**
  - Local `HEAD` đang đứng ở **`2c7ca34`** (bài review PR #33 của Reviewer trước).
  - **`origin/main` đã có commit mới tới `91d69bf` (tag `v1.6.0`), CHƯA pull và CHƯA review**, gồm:
    1. **PR #34 (`77824e7` / merge `6bc1a39`):** Sửa các lỗi từ review `2c7ca34` (đệ quy `e.peek`, `crawlerLoginJS`, khóa `SignedOut`, sign-out paths).
    2. **PR #35 (`782e484` / merge `c828b88`):** Sửa kỳ vọng E2E trong `scripts/check_demo.py` cho one-mode (dev báo `7/7` pass và **trực tiếp nhờ Reviewer kiểm tra xem các kỳ vọng sửa mới có quá lỏng không**; đồng thời ghi nhận 1 **phát hiện phụ chưa sửa**: trong bộ `roles`, bản ghi thử tạo qua `POST /api/admin/tasks` phản hồi `201 {"id":1,...}` nhưng **bị trống `object_id`** nên không có bước Safe Write nào và không dọn được).
    3. **Release `v1.6.0` (`405c556` / merge `91d69bf`):** Gắn tag `v1.6.0`.
- **Trạng thái Lab 1:**
  - Lượt chạy gần nhất được đối chiếu là job `1e2a6558` trên bản cũ `v1.5.1-35` (`82/100` trên traffic log, `0` `safety_violations`, `2/2` `idempotency_key` duy nhất).
  - `lab-100-api/.runtime/lab.db` **hiện vẫn còn dữ liệu thử bẩn** từ các lượt trước (`requests: 40`, `projects: 10`, `vendors: 14`, `request_items: 37`, `attachments: 16`, `comments: 37`, `expense_tags: 4`, `timeout_probe_logs: 2`) — **chưa reset** vì đang chờ User cho phép.
  - Dev **chưa** cập nhật server 8989 lên `v1.6.0` và **chưa** chạy lượt crawl xác nhận trên Lab 1.
- **Việc đầu tiên AI Reviewer mới cần làm (khi User yêu cầu bắt đầu review):**
  1. Pull `origin/main` (`91d69bf` / `v1.6.0`).
  2. Audit trọn vẹn PR #34 (`6bc1a39`), PR #35 (`c828b88` — đặc biệt soi kỹ `scripts/check_demo.py` và nguyên nhân `object_id` rỗng ở `POST /api/admin/tasks`), và release `405c556`.
  3. Chạy `go test -count=1 ./crawler/... ./modelcfg/...` + `go vet ./...`, ghi kết quả vào `SAS-Crawler/RESPONSE.md` rồi commit & push `origin main`.
  4. Nhắc User xem có muốn reset Lab 1 sạch (`reset_lab.ps1`) trước lượt chạy xác nhận `v1.6.0` hay không.
