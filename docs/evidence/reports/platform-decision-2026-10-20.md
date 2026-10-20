# Cập nhật quyết định nền tảng — 20/10/2026

**Quyết định từ người dùng:** bỏ EKS, dùng ba EC2 tự dựng Kubernetes; baseline 1 control plane + 2 worker, giữ AWS và Argo CD.

**Phạm vi lần cập nhật:** tài liệu và sơ đồ, từ source snapshot `fcf95cfe191a25d41a73009f82bb20cf7a56a0ec` cùng bản nháp mạng local. Không tạo/xóa AWS resources, không chạy bootstrap hoặc gọi model.

## Thay đổi để người triển khai đọc

- [Baseline ba EC2](../../engineering/infrastucture/kubernetes-on-ec2.md): phần đã chốt, bootstrap/PKI/etcd, identity/storage, giới hạn HA và bàn giao.
- [Network](../../engineering/infrastucture/network-design.md): public/private, số AZ, egress và API access còn review; không áp dụng EKS endpoint toggle.
- [AWS constraints](../../architecture/aws-account-constraints.md): dự toán gồm cả control-plane EC2, disk/IP/network; credit hiện tại/expiry chưa đối chiếu live.
- Kiến trúc, toolchain, lifecycle, kế hoạch và high-level Excalidraw/Mermaid/PNG/SVG cập nhật cùng platform; model/provider tiếp tục do Phú quyết định.

## Bảo toàn tài liệu

Giữ bản nháp [mạng EKS ngày 17/10](../../archive/network-design-eks-2026-10-17.md) và [ngân sách EKS ngày 16/10](../../archive/aws-account-constraints-eks-2026-10-16.md) trong archive; chỉ thêm chú thích lịch sử và điều chỉnh liên kết theo vị trí mới. Báo cáo audit cũ và thông tin đề tài của các nhóm khác giữ nguyên bối cảnh.

## Kiểm tra và giới hạn

Kiểm tra tài liệu gồm link/anchor, CIDR ví dụ, Markdown/code fences, scene IDs/bindings, Mermaid nhúng so với file source và quan hệ giữa Mermaid/Excalidraw. Sơ đồ high-level được xuất lại, kiểm tra hình ảnh; 13 khối và 15 quan hệ logic giữ nguyên.

Kết quả: 47 Markdown, 372 liên kết nội bộ, 38 anchor và 4 subnet CIDR ví dụ được kiểm tra; 22 Mermaid render thành công, 0 lỗi. Excalidraw gồm 69 phần tử native, không có ảnh raster bên trong scene. Cả 43 Markdown trước thay đổi còn hiện diện; 4 báo cáo và 5 bản archive cũ giữ nguyên byte. Hai bản archive mới giữ nội dung cũ sau khi chuẩn hóa liên kết theo vị trí.

Đối chiếu snapshot để xác nhận các Markdown cũ còn tồn tại, hai bản archive giữ nội dung theo thời điểm, không có thay đổi source/workflow/config/dataset và không xóa file. Các kiểm tra này chỉ xác nhận tài liệu/asset; không chạy lại test ứng dụng, benchmark, cloud deployment, storage recovery hoặc SLO. Bootstrap, version/CNI, sizing, network và workload identity vẫn cần triển khai/nghiệm thu riêng.
