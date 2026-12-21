# Công cụ vận hành NT548

- [Infrastructure Azure](../infrastructure/README.md): Terraform và Ansible.
- [README Azure](../README_AZURE.md): runtime, SSH, Jenkins, Argo CD.
- `pwsh ./ops.ps1 check`: kiểm CLI local.
- `pwsh ./ops.ps1 lint powershell` và `bash scripts/quality/check-bash.sh`: kiểm chất lượng source.
- `pwsh ./ops.ps1 test powershell`: mock test toolchain và entrypoint.

CI thực thi các script trong ci/ theo Jenkinsfile Azure. Không chạy lệnh AWS infrastructure từ hướng dẫn lịch sử.
