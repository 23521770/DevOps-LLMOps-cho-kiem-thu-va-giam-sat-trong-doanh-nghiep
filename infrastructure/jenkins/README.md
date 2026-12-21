# Jenkins Agent trên Azure

Controller chạy trong Kubernetes; inbound Agent ci-linux-1 (label ci-linux) và BuildKit chạy trên worker-2; không còn EC2 CI riêng.

| Playbook | Mục đích |
| --- | --- |
| 30-azure-ci-storage.yml | Chỉ đọc: xác minh Azure identity, SSD 64 GiB, ext4 và hai bind mount |
| 31-azure-agent-maintenance.yml | Chỉ đọc: kiểm tra service, runtime user, toolchain và BuildKit socket |
| 32-azure-agent-setup.yml | Plan/Apply/Verify cài Agent Java/Node/Gitleaks, TLS |
| 33-azure-image-tools-setup.yml | Plan/Apply/Verify cài rootless BuildKit và Trivy |
| 34-azure-skopeo-setup.yml | Plan/Apply/Verify Skopeo APT, có guard checksum |

```bash
cd infrastructure/jenkins/ansible
ansible-playbook playbooks/30-azure-ci-storage.yml
ansible-playbook playbooks/31-azure-agent-maintenance.yml
```

Toolchain quan sát: BuildKit 0.35.0, Trivy 0.76.2, Node 22.23.4, Gitleaks 8.24.2. Skopeo 1.13.3 theo yêu cầu CI, cần kiểm tra runtime. Kết nối controller dự kiến HTTPS 10.0.1.12:32080; chứng chỉ phải có đúng SAN, không tắt TLS. Agent secret 0600 ngoài Git và cert phải được người vận hành cung cấp. Playbook 32/33/34 mặc định Plan, yêu cầu xác nhận riêng azure_rebuild_confirmed=true khi Apply. Chỉ chạy Apply trong đợt khôi phục được review, không khi pipeline đang chạy; các mount phải có sẵn. Không tự tạo filesystem hoặc ghi fstab vì chưa đối chiếu UUID/fstab hiện tại. Playbook 34 yêu cầu thêm SHA-256 từ Plan. Chưa chạy Apply trên Azure hiện tại.

Jenkins UI xác nhận ci-linux-1 Online; việc systemd báo active không tự chứng minh controller đã kết nối.
