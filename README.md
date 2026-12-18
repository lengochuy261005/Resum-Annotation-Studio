# Resum Annotation Studio — Local workstation (v0.1)

Một lần gán nhãn CV → hai bộ dữ liệu: **YOLO Layout Detection** và **NER**.
Công cụ chạy bằng FastAPI + HTML/CSS/JavaScript, lưu dữ liệu trên máy, không gọi dịch vụ AI đám mây.
Không cần Node.js, GPU hoặc tài khoản. Đây là prototype cho một người dùng, không mở cổng qua LAN.

## 1. Cài đặt Windows

1. Cài Python 3.10+ (khuyến nghị 3.11/3.12). Giải nén toàn bộ thư mục.
2. Mở Command Prompt hoặc PowerShell tại thư mục.
3. Double-click `start.bat` hoặc chạy các lệnh sau:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe server.py
```

Mở **http://127.0.0.1:8765** trong Edge/Chrome. Lần đầu cần Internet để cài Python packages nếu chưa có. Sau khi cài xong, xử lý local không cần Internet.
Nếu dùng chung venv Resum đã có các dependency tương thích, có thể gọi Python từ venv đó để chạy server.py.

### OCR ảnh bằng Tesseract

Cài Tesseract trên Windows, gồm language pack **vie** và **eng**. Thêm thư mục chứa tesseract.exe vào PATH hoặc đặt biến môi trường:

```powershell
$env:TESSERACT_CMD = "C:\Program Files\Tesseract-OCR\tesseract.exe"
& $env:TESSERACT_CMD --list-langs
.\.venv\Scripts\python.exe server.py
```

Kiểm tra phải có vie và eng để OCR tiếng Việt/Anh. Nếu cài trước rồi, tool sẽ tự phát hiện executable trong PATH.
Không cần OCR engine để trích xuất text layer trong PDF có chữ. Auto ưu tiên text layer; nếu vùng không có text sẽ gọi Tesseract. Chọn "Tesseract (ảnh)" để OCR lại vùng PDF scan hoặc vùng text layer lỗi. Có thể nhập văn bản thủ công nếu OCR chưa cài.
Tesseract là phần mềm riêng, không đóng gói cùng ZIP.

## 2. Sử dụng

1. Bấm **Nhập PDF / ảnh**, chọn một hoặc nhiều tệp (PDF, JPG, PNG, WebP, BMP, TIFF; tối đa 40 MB và 40 trang mỗi tệp).
2. Chọn tài liệu bên trái, chuyển trang bằng nút ‹ ›.
3. Chọn **Vẽ box**, kéo chuột trên trang. Chọn loại layout ở bên phải. Box mới mặc định OTHER.
4. Chọn box để kéo vị trí, kéo bốn góc để resize, hoặc nhập x0/y0/x1/y1 theo pixel. Xóa box nếu sai. Undo/Redo trong một phiên làm việc.
5. Dùng ↑ ↓ để thay đổi thứ tự đọc của vùng trong trang.
6. Bấm **Đọc text vùng này** hoặc **OCR tất cả vùng**. Kiểm tra ảnh với OCR; sửa văn bản trong textarea.
7. Bôi đen cụm từ trong textarea, chọn một trong 15 entity labels, bấm **Gán nhãn**. Không cho nhãn chồng lấn. Nếu đổi text, tool xóa các nhãn NER cũ của vùng đó để tránh sai offset; có thể Undo và gán lại.
8. Mở **Chỉnh JSON vùng** để sửa trực tiếp label, bbox, text và entities. Công cụ kiểm tra các span trước khi áp dụng. Lịch sử OCR giữ riêng trong project.
9. Bấm **Xác minh vùng + NER** sau khi kiểm tra; xác minh cả vùng không có text nếu chủ ý. Khi mọi vùng đã duyệt và không bỏ sót vùng nào, bấm **Xác nhận trang đầy đủ**. Nếu chỉ có một trang trống có thể xác nhận nó như negative image; đừng làm vậy khi còn nội dung chưa gán nhãn.
10. Bấm **Lưu phiên bản** (Ctrl+S), sau đó **Xuất dataset**. Tool không xuất tài liệu chưa xác minh toàn bộ trang. **Xuất tất cả đã duyệt** gom các tài liệu đã duyệt và lưu trên máy.
11. Mở lại tool: danh sách CV và phiên bản đã lưu sẽ còn nguyên. Không đóng tab khi chưa lưu.

Phím tắt: **B** vẽ, **V** chọn, **Delete** xóa box, **Ctrl+Z** Undo, **Ctrl+Shift+Z** Redo, **Ctrl+S** lưu.

## 3. Nhập dự đoán layout từ Resum

Tool hỗ trợ JSON của `cvparse.pipeline.PipelineResult.to_dict()` có `pages` (index,width,height) và `regions` (page,label,bbox,text,source,score,...). Chọn đúng PDF/ảnh gốc rồi bấm **Nhập JSON**.

- Kiểm tra số trang, tỷ lệ chiều rộng/cao; rescale tọa độ từ kích thước render cũ sang kích thước trang hiện tại.
- Không tự nhận định hai tài liệu giống nhau chỉ vì tỷ lệ khớp: người dùng vẫn phải đối chiếu ảnh.
- Dữ liệu dự đoán chưa được xác minh khi nhập; nguyên bản từng region được giữ ở import_original.
- Không có tích hợp YOLO inference tự động trong v0.1; sử dụng YOLO pipeline Resum để tạo JSON rồi import. Có thể vẽ box hoàn toàn thủ công mà không cần checkpoint.

## 4. Dataset đầu ra

Tệp resum-dataset.zip:

```text
layout/
  images/             # ảnh PNG các trang đúng kích thước box
  labels/             # YOLO: class_id center_x center_y width height (chuẩn hóa 0..1)
  classes.txt         # class IDs theo Resum 9 lớp
  class_mapping.json  # ánh xạ các lớp layout chi tiết
ner/
  tasks.json          # format Label Studio tương thích ner/data.py của Resum
review/
  projects.json       # region, pixel bbox, verified text, entity offsets, OCR history
manifest.json         # revision, số tài liệu, số trang, thông tin split
```

**Layout** dùng đúng thứ tự 9 class của Resum tại commit d1858bd: NAME, CONTACT, SUMMARY, EDUCATION, EXPERIENCE, SKILLS, ACHIEVEMENT, OTHER, JOB_TITLE. Giao diện gán được 13 lớp chi tiết; khi xuất YOLO, CERTIFICATION/LANGUAGE → EDUCATION; PROJECT → EXPERIENCE; REFERENCE → OTHER. UNASSIGNED được dùng cho vùng text ngoài box; không xuất thành positive YOLO box, nhưng text vào NER OTHER.

**NER** dùng schema 15 nhãn: PERSON, EMAIL, PHONE, ADDRESS, URL, SCHOOL, DEGREE, MAJOR, GPA, SKILL, JOB_TITLE, ORG, DATE, CERT, ISSUER. Task một CV, text các vùng nối bằng dòng trống theo thứ tự trang/vùng. Các thực thể dùng half-open character offsets Unicode (Python), không phải byte offsets. Section labels đồng bộ class layout đã gộp. Không phải output BIO trực tiếp: `ner/data.py` có sẵn chuyển span sang BIO.

Dataset xuất **chưa chia train/dev/test**. Trước khi train, gom họ tài liệu và template trùng/gần trùng để tránh leakage, tạo fixed split. Không dùng toàn bộ dataset vừa xuất làm tập test lại. File `classes.txt` chỉ là class map, không phải YOLO `data.yaml`; cần tạo data.yaml sau chia tập.
Với NER, có thể kiểm tra loader Resum bằng file tasks.json, rồi chạy train với tập đã split hoặc `--export` để smoke test (loader hiện có chia ngẫu nhiên theo CV, chưa chống trùng template). Giữ 15 nhãn cố định theo đề cương, không tự suy nhãn từ test.

## 5. Bảo toàn dữ liệu và giới hạn

- Lưu dữ liệu vào `workspace/<document-id>/` gồm source gốc, ảnh từng trang, project.json, các revision trong history/. Không tự ghi đè tệp nguồn.
- Có thể đổi thư mục workspace bằng `RESUM_STUDIO_DATA` trước khi chạy.
- Ảnh PDF render mặc định tối đa cạnh dài 3000 px, thường 144 dpi; bbox luôn theo pixel trên ảnh xuất, không phải PDF point. Ảnh đầu vào giữ kích thước sau EXIF orientation.
- OCR history không bị ghi đè khi chỉnh văn bản. Nếu box đổi, cần đối chiếu hoặc OCR lại.
- Không dùng web này qua mạng LAN/public; chưa có login/phân quyền. Không đẩy workspace lên GitHub. Chỉ dùng CV có quyền sử dụng. Sao lưu workspace và bảo vệ ổ đĩa chứa dữ liệu cá nhân.
- Dự đoán layout tự động, VLM, tự nhận diện NER, tự split dataset và fine-tuning không có trong v0.1; các chức năng này có thể tích hợp với code Resum hiện hữu.
- Các tệp sample chỉ là CV giả lập.

## 6. Kiểm thử

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Đã chạy 4 kiểm thử backend: nhập PDF và lấy text region, save + ZIP YOLO/NER, nhập ảnh và chặn span sai/chưa duyệt, OCR ảnh tiếng Anh bằng Tesseract, giới hạn Host localhost. JavaScript qua node --check. Môi trường kiểm thử không có trình duyệt Chromium thực thi được, nên chưa xác nhận UI bằng browser automation. Gói ngôn ngữ tiếng Việt chưa có ở môi trường kiểm thử, cần thử trên máy Windows.
"# Resum-Annotation-Studio" 
