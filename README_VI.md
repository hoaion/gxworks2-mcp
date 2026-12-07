# gxworks2-mcp — Hướng dẫn tiếng Việt

MCP server cho phép AI agent **lập trình PLC Mitsubishi trong GX Works2** trực tiếp: kiểm tra
ladder/ST, gõ vào editor, Convert, lưu file `.gxw` và chạy thử trên **GX Simulator2**, không cần
"computer use" (chụp màn hình rồi click).

Dùng được với mọi AI agent hỗ trợ MCP chạy cục bộ: Claude Desktop, Claude Code, Cursor,
VS Code (Copilot), Windsurf, Gemini CLI, OpenAI Codex, Cline, LM Studio…

> **Mặc định chỉ làm offline.** Tool duy nhất chạm tới PLC thật là `gx_write_to_plc`, tắt cho
> tới khi bạn tự bật (xem mục "Ghi xuống PLC thật").

### Ghi xuống PLC thật (phải tự bật)

1. Thêm `"GXMCP_PLC_WRITE_ENABLE": "1"` vào `env` của server `gxworks2` trong cấu hình MCP của
   agent, rồi khởi động lại agent.
2. `gx_write_to_plc()` (xem trước): mở Online > Write to PLC, chọn Parameter + Program, báo thông
   tin kết nối và **để hộp mở sẵn** với lựa chọn đó — **không ghi gì**. Nếu không ghi thì đóng
   bằng `gx_dismiss_dialog("Close")`.
3. `gx_write_to_plc(preview=False, confirm_project="<tên file>")`: ghi thật, dùng luôn hộp đang mở
   (không mở lại); tên phải khớp project đang mở.
4. PLC đang RUN thì GX Works2 hỏi remote STOP (máy sẽ dừng): tool trả lời **No** trừ khi có
   `allow_remote_stop=True`; remote RUN sau khi ghi cần `allow_remote_run=True`. Câu hỏi lạ được
   giữ nguyên và báo lại.

Đích ghi là Connection Destination trong GX Works2; tool từ chối khi GX Simulator2 đang chạy.
Hãy chắc chắn máy an toàn trước khi cho phép STOP/RUN.

---

## 1. Yêu cầu

- Windows 10/11, máy có cài **GX Works2** (nên dùng giao diện tiếng Anh).
- **Python 3.10+ bản 64-bit** — khi cài nhớ tick **"Add python.exe to PATH"**.
- Tùy chọn: MX Component (V5) nếu muốn dùng các tool `mx_*`.

## 2. Cài đặt (3 bước)

1. Giải nén vào một thư mục **cố định**, ví dụ `C:\Tools\gxworks2-mcp`.
2. Double-click **`install.bat`**: tạo `.venv`, cài thư viện, tự kiểm tra, rồi **hỏi muốn đăng ký
   với AI agent nào** (tự phát hiện các agent có trên máy). Gõ số tương ứng hoặc Enter để chọn tất cả.
3. Khởi động lại agent, rồi hỏi: *"gọi gx_status"*.

| File | Dùng khi |
|---|---|
| `install.bat` | Cài lần đầu, hoặc sau khi di chuyển thư mục |
| `register.bat` | Thêm server vào một agent khác sau này |
| `doctor.bat` | Kiểm tra mọi thứ, ghi `doctor_report.txt` (gửi file này khi cần hỗ trợ) |
| `uninstall.bat` | Gỡ khỏi tất cả agent (file cấu hình cũ được sao lưu) |
| `mcp-config-examples\` | Cấu hình mẫu (đúng đường dẫn máy bạn) để dán tay cho agent khác |

Mọi file cấu hình đều được **sao lưu** trước khi sửa (`*.backup-YYYYmmdd-HHMMSS`), và chỉ mục
`gxworks2` được thêm/thay — các server và thiết lập khác giữ nguyên.

### Agent được hỗ trợ tự động

Claude Desktop · Claude Code · Cursor · VS Code · Windsurf · Gemini CLI · OpenAI Codex.
Agent khác: dùng lệnh sau (có trong `mcp-config-examples\ALL_SNIPPETS.txt`):

```
transport: stdio
command:   <thư mục cài>\.venv\Scripts\python.exe
args:      -m gxworks2_mcp
```

## 3. Các tool

| Nhóm | Tool | Chức năng |
|---|---|---|
| Kiểm tra (không cần GX Works2) | `validate_ladder`, `validate_st`, `list_cpu_profiles` | Cú pháp, dải device (X/Y bát phân trên FX), cân bằng LD/ANB/ORB/MPS, double coil… |
| Trạng thái | `gx_status`, `gx_screenshot`, `gx_dialogs`, `gx_dismiss_dialog` | Tiêu đề/số step/chế độ/mô phỏng, ảnh riêng cửa sổ GX Works2, xử lý dialog |
| Project | `gx_new_project`, `gx_open_project`, `gx_save_as` | Tạo project trống mới (Project > New, CPU theo `cpu`), mở `.gxw` (tự khởi động GX Works2), lưu thành file mới — không tự bỏ thay đổi hay ghi đè (`save_current` / `discard_current` sau khi hỏi người dùng). Lưu là tự động: mọi tool sửa đều lưu (Ctrl+S) sau khi sửa xong (`save=False` để bỏ qua) |
| Soạn thảo | `gx_enter_ladder` (`position=end/start/cursor`, `dry_run`, `save`), `gx_paste_st`, `gx_convert`, `gx_clear_program`, `gx_move_cursor`, `gx_send_keys` | Thêm dòng ladder (Rung) **có nhánh** (OR/ANB/ORB/MPS/MRD/MPP, nhiều ngõ ra) ở cuối/đầu chương trình bằng nạp CSV — không gõ phím, GX có thể nằm nền, ~3–4 s, có kiểm tra và tự lưu (`method="draw"` / `position="cursor"` vẽ từng ô như cũ), dán ST, Convert + lưu, xóa chương trình, phím chỉnh sửa an toàn |
| Ladder có sẵn | `gx_read_program`, `gx_edit_rungs`, `gx_goto`, `gx_replace_rung`, `gx_insert_rung`, `gx_delete_rung` | Đọc chương trình thành instruction list theo từng dòng ladder (Rung), có số step; nhảy tới step/Rung; thay / chèn / xoá Rung qua "Edit List of Ladder Block" của GX Works2 (Convert ngay, có nhánh) |
| Device | `gx_find_device`, `gx_replace_device`, `gx_cross_reference` | Device dùng ở đâu (tiếp điểm/coil/toán hạng, cả K2Y010), đổi device toàn chương trình (xem trước rồi mới áp dụng), coil trùng / coil không ai đọc / tiếp điểm không ai lái |
| Chú thích | `gx_set_device_comments`, `gx_read_device_comments`, `gx_set_statements_notes`, `gx_set_statement`, `gx_set_note`, `gx_read_statements_notes` | Ghi Device Comment thẳng vào project (giữ tiếng Việt có dấu; các device liền nhau như M0..M5 chỉ tìm 1 lần, comment đã đúng thì bỏ qua); nhiều Statement (cho phép nhiều dòng) + Note trong một lần nạp CSV, không gõ phím (~2,6 s; `method="dialog"` = hộp Batch Edit cũ); Statement cho từng Rung, Note cho từng ngõ ra (ANSI: tự bỏ dấu); liệt kê toàn bộ |
| Giá trị mô phỏng | `gx_sim_read`, `gx_sim_write`, `gx_sim_watch`, `gx_sim_test` | Đọc/ghi bit, word (`D0`, `D0:32`, `K2Y0`), timer/counter trong GX Simulator2 qua MX Component (mỗi lần đọc là một ảnh chụp đồng thời); theo dõi device theo thời gian (ms ON/OFF, chu kỳ, đổi cùng lúc); kịch bản set/wait/expect/watch, báo đạt/không đạt. Lưu ý: GX Simulator2 chạy FX với chu kỳ quét ~100 ms nên thời gian dưới ~200 ms chỉ gần đúng |
| PLC thật, chỉ đọc (phải bật) | `gx_verify_with_plc`, `gx_read_from_plc` | So project với PLC (trả về danh sách kết quả); sao lưu chương trình trong PLC ra file .gxw mới (không đè project đang mở). `items="program"` (mặc định) hoặc `"parameter+program"` |
| Kết nối | `gx_connection` | Xem cổng COM / tốc độ / PLC mode, hoặc đặt tốc độ serial (chỉ đổi thiết lập trong project) |
| Mô phỏng | `gx_sim_start`, `gx_sim_set_bits`, `gx_sim_stop` | Chỉ GX Simulator2; đặt giá trị device bị từ chối nếu simulator không chạy |
| File | `read_table_file`, `learn_comment_template`, `make_comment_csv`, `save_text_file` | Đọc I/O list Excel/CSV, tạo CSV comment |
| Tùy chọn | `mx_read_devices`, `mx_write_devices` | MX Component, chỉ station mô phỏng, mặc định tắt |
| PLC thật (phải bật) | `gx_write_to_plc` | Online > Write to PLC (Parameter + Program). Tắt nếu chưa đặt `GXMCP_PLC_WRITE_ENABLE=1`; mặc định `preview=True` không ghi gì |
| Bảo trì | `gx_reload_code` | Nạp lại code sau khi cập nhật, không cần khởi động lại agent |

Server tự gửi cho agent **quy trình làm việc và quy tắc an toàn**, nên agent nào kết nối cũng biết
thứ tự: kiểm tra trạng thái → validate → sao lưu → nhập → Convert → lưu → mô phỏng.

### Dừng tool đang chạy (phím Esc)
Mỗi tool GX chạy trong một luồng riêng của server (lần lượt từng tool). Khi tool đang chạy, **bấm Esc**
(ở bất kỳ cửa sổ nào) — hoặc dừng agent — tool dừng ở điểm an toàn kế tiếp, thường trong 0,1 s:
không gõ thêm phím nào, huỷ hộp đang mở (Edit List, Statement/Note Batch Edit, Enter Symbol…),
**không lưu** project, và báo agent dừng lại hỏi bạn. Phím do chính server gõ không bị nhầm là phím
của bạn. Các bước không được cắt ngang (nạp CSV + kiểm tra + khôi phục, lưu, truyền PLC, mở project,
bật/tắt simulator) chạy xong rồi mới dừng. `GXMCP_ESC_STOP=0` tắt phím Esc (dừng agent vẫn có tác dụng).

## 4. Ví dụ yêu cầu cho agent

- *"Mở `C:\...\Project R1\01.gxw`, thêm một dòng ladder (Rung): X5 bật M100 ở cuối chương trình, Convert và lưu."*
- *"Viết chương trình đèn giao thông Đỏ 10s, Xanh 8s, Vàng 3s cho FX3U, lưu thành `02.gxw`, rồi chạy mô phỏng bật X0 và kiểm tra."*

## 5. Giới hạn hiện tại

- Dòng ladder có nhánh được dàn lên lưới rồi vẽ từng ô (tiếp điểm, đường nối bằng Ctrl+→ /
  Ctrl+↓, coil; `GXMCP_LINE_DIALOG=1` quay về cách cũ dùng hộp F9 / Shift+F9, chậm hơn). Mỗi dòng tối đa 11 tiếp điểm theo chiều ngang; `gx_enter_ladder(dry_run=True)`
  cho xem hình dạng chữ của từng dòng trước khi gõ.
- Đọc chương trình bằng một lần Edit > Write to CSV File: khoảng 1–2 giây cho mọi kích thước
  (200 Rung trong 1,5 s), có cả Statement và Note; kết quả được nhớ tạm tới khi tiêu đề cửa sổ
  (số step) đổi. Sửa Rung cần GX Works2 1.5xx trở lên, khoảng 2–3 giây/Rung, chỉ gõ các dòng
  thay đổi. `gx_delete_rung` dùng NOP Batch Delete nên cũng xoá các NOP khác trong chương trình
  (có báo lại); xoá nhiều Rung trong một lần gọi bằng `more=[{"step":..,"expect_first":..}]`
  (một lần NOP Batch Delete, ~2 giây/Rung).
- **Nhiều thay đổi một lần: `gx_edit_rungs(edits=[...])`** (thay / chèn / xoá / thêm cuối trong một
  lần gọi). Chương trình được xuất CSV, sửa trong Python, nạp lại bằng Edit > Read from CSV File,
  rồi xuất lại để so sánh; nếu khác thì nạp lại chương trình gốc. 30 thay đổi trên chương trình
  200 Rung: 3,2 giây. Rung không đổi giữ nguyên Statement và Note.
- Các lệnh menu (Open, Save, Save As, Start/Stop Simulation, Modify Value, Jump, Edit List,
  Next Ladder Block, NOP Batch Delete) được gửi bằng mã lệnh của GX Works2, không click thanh
  menu; chỉ các mã này được phép. Lệnh Online (Read/Write/Verify
  PLC) không thể gửi.
- Gõ lệnh ladder dựa trên giao diện tiếng Anh; ngôn ngữ khác có thể cần chỉnh `gui.py`.
- GX Works2 và agent phải chạy cùng mức quyền (cùng thường hoặc cùng "Run as administrator").
- **Không dùng chuột/bàn phím** trong lúc agent đang gõ vào GX Works2.

## 6. Biến môi trường

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `GXMCP_WORKDIR` | `Documents\GXWorks2-MCP` | Thư mục lưu file sinh ra |
| `GXMCP_PLC_WRITE_ENABLE` | `0` | `1` = cho phép `gx_write_to_plc` ghi xuống PLC thật (kèm cả đọc/verify) |
| `GXMCP_PLC_READ_ENABLE` | `0` | `1` = chỉ cho phép `gx_verify_with_plc` / `gx_read_from_plc` |
| `GXMCP_SERIAL_SPEED` | – | vd. `38.4`: tự đặt lại sau mỗi lần mở project (GX Works2 đặt lại tốc độ khi mở project, không lưu trong .gxw) |
| `GXMCP_SIM_CPU_CODE` | – | Mã CPU MX Component cho `gx_sim_*` khi CPU không phải FX3U/FX3G/Q03UDE/L26 |
| `GXMCP_TITLE_RE` | `.*GX Works2.*` | Regex tên cửa sổ |
| `GXMCP_ESC_STOP` | `1` | `0` = phím Esc không dừng tool đang chạy |
| `GXMCP_PROFILE_FILE` | – | JSON khai báo lại dải device (xem `profiles.example.json`) |
| `GXMCP_MX_ENABLE` / `GXMCP_MX_STATION` / `GXMCP_MX_ALLOW_WRITE` | `0` / – / `0` | Tool MX Component |

## 7. Gỡ lỗi

| Hiện tượng | Cách xử lý |
|---|---|
| Agent không thấy tool gxworks2 | Thoát hẳn và mở lại agent; chạy `doctor.bat` |
| "GX Works2 window not found" | Mở GX Works2 trước, hoặc dùng `gx_open_project` |
| Gõ không ăn / sai chỗ | GX Works2 và agent cùng mức quyền; không đụng chuột/bàn phím |
| Đã di chuyển thư mục | Chạy lại `install.bat` |

## Giấy phép

MIT - xem [LICENSE](LICENSE).
