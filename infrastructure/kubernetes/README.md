# Kubernetes trên Azure

Xem [hướng dẫn infrastructure](../README.md) để tạo inventory Azure (không lưu hosts.yml thật vào Git).

- 00-preflight: kiểm topology, SSH, Python, Ubuntu, private IP, sudo.
- 10–58: cấu hình máy, containerd, Kubernetes, kubeadm, worker join và các bước bootstrap có guard.
- 59–68: các bước GitOps/nền tảng Kubernetes tương ứng trong thư mục playbooks; chỉ chạy khi cần và review điều kiện của từng file.
- 70–72: Jenkins và provider credentials (Bedrock/OpenAI) tùy cấu hình; secrets ngoài Git.
- 90-azure-maintenance: đối chiếu Azure IMDS, 3 node Ready, dịch vụ active/enabled, swap và forwarding; **chỉ đọc**.

```bash
cd infrastructure/kubernetes/ansible
ansible-playbook -i inventories/azure/hosts.yml.example playbooks/90-azure-maintenance.yml --syntax-check
ansible-playbook -i inventories/azure/hosts.yml playbooks/90-azure-maintenance.yml
```

Không chạy bootstrap 00–72 đồng loạt trên cụm đang vận hành. Workload hiện tại được quản lý bởi manifest Azure trong gitops/ và Argo CD. Các playbook cũ là công cụ dựng mới/khôi phục, không phải bằng chứng đã chạy ở Azure.
