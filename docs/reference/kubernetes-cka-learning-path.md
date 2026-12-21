# Học Kubernetes và ôn CKA qua đồ án LLMOps

**Owner:** Phúc; Lân hỗ trợ cluster, Vân review GitOps. **Đối chiếu nguồn:** 26/10/2026. Đây là lộ trình học và tiêu chí bài tập, không phải bằng chứng đã làm xong các lab. Kết quả thực hành ghi tại [checklist chung](../evidence/README.md); hướng dẫn vận hành nằm ở [README Kubernetes](../../infrastructure/kubernetes/README.md).

## 1. Học để tự giải thích và xử lý được hệ thống

Mỗi chủ đề bắt đầu bằng một vấn đề của đồ án: dev dùng nhiều tài nguyên, Pod không chạy, Service không có endpoint, dữ liệu mất sau khi tạo lại Pod. Sau đó mới chọn tài nguyên Kubernetes để giải quyết. Người học tự viết manifest và chạy lệnh; người hướng dẫn đọc output thật rồi giải thích bước kế tiếp.

Nhịp một bài: hiểu vấn đề → dự đoán hành vi → viết một phần YAML → kiểm tra → chạy trong đúng phạm vi → đọc Events/status → sửa lỗi → đưa cấu hình phù hợp vào GitOps. Mỗi lượt chat hướng dẫn một bước có kết quả cần trả về; không coi lệnh chưa trả output là đã làm xong. Cứ sau một cụm hoàn chỉnh sẽ có một bài tập ngắn không nhìn lời giải.

Ba câu hỏi phải trả lời sau mỗi bài:

1. API server, controller, scheduler và kubelet mỗi thành phần làm gì trong tình huống này?
2. Lệnh nào chứng minh kết quả, ngoài thông báo `created` hoặc `configured`?
3. Nếu làm lại trên một namespace/lab mới, mình có tự viết và chẩn đoán được không?

## 2. Khung CKA được dùng để thiết kế bài tập

Đây là cách nhóm ánh xạ **curriculum công khai** sang thực hành của đồ án, không phải dự đoán câu hỏi sẽ xuất hiện trong kỳ thi.

| Nhóm kỹ năng CKA | Trọng số | Thực hành gắn với đồ án |
|---|---:|---|
| Cluster Architecture, Installation & Configuration | 25% | kubeconfig/context, kubeadm, RBAC, CRI/CNI/CSI, Helm/Kustomize, CRD/operator; lifecycle/HA học thêm trong lab riêng |
| Workloads & Scheduling | 15% | Deployment, rollout/rollback, ConfigMap/Secret, requests/limits, probes, affinity/taints, autoscaling khi có metrics phù hợp |
| Services & Networking | 20% | Service/EndpointSlice, DNS/CoreDNS, NetworkPolicy; bài học về Ingress/controller và Gateway API |
| Storage | 10% | PV/PVC, StorageClass/provisioner, access modes, reclaim policy và dữ liệu qua vòng đời Pod |
| Troubleshooting | 30% | Đọc Events/logs, phân biệt admission/scheduling/runtime, sửa Service/DNS, chẩn đoán node/control-plane trong đúng lab |

Nguồn trọng số: [CNCF CKA curriculum](https://github.com/cncf/curriculum/blob/master/cka/README.md). Phạm vi chi tiết, kỳ thi thực hành hai giờ và phiên bản tại ngày tra cứu: [Linux Foundation CKA](https://training.linuxfoundation.org/certification/certified-kubernetes-administrator-cka/).

Trang CKA đang ghi **Kubernetes v1.37**. Source đồ án pin **v1.36.5** ở [bootstrap-versions.yml](../../infrastructure/kubernetes/ansible/vars/bootstrap-versions.yml); version đang chạy cần đọc từ cluster. Các bài cơ bản sẽ dùng API phù hợp với cluster hiện có. Trước khi thi phải đối chiếu lại version, handbook và tài nguyên được phép tra cứu. Bài luyện đúng version thi có thể dùng lab cục bộ riêng; không tự nâng cluster đồ án để chạy theo version thi.

## 3. Ranh giới giữa thực hành và cấu hình đồ án

| Phạm vi | Cách làm |
|---|---|
| Đọc trạng thái cluster đồ án | Dùng đúng kubeconfig/context; ưu tiên các lệnh get/describe/logs có phạm vi rõ |
| Cấu hình thật của ba môi trường | Manifest ở `gitops/`, review rồi Argo CD Sync; Verify trạng thái thực và hành vi |
| Bài tập viết lệnh/YAML thủ công | Dùng namespace tạm được tạo riêng, không do Argo quản lý; scope tài nguyên và cleanup được giải thích trước |
| Lỗi Pod/Service trong namespace lab | Chỉ dùng workload giả, lượng tài nguyên nhỏ và giới hạn, không dùng dữ liệu/credentials RAG thật |
| Hỏng control plane, sửa static Pod, nâng cấp node, drain/etcd restore | Chạy trên cluster lab riêng có thể phục hồi; chỉ quan sát các thành phần tương ứng trên cluster đồ án ở giai đoạn này |

Cluster đồ án có một control plane và hai worker; node pressure, CNI hoặc etcd lỗi có thể ảnh hưởng cả ba môi trường. Namespace không cô lập các lỗi cấp cluster. Không mở thêm EC2 để học khi chưa có quyết định ngân sách; lab riêng không được mặc nhiên coi là đã có sẵn.

Giữ ownership: Terraform quản lý AWS; Ansible quản lý bootstrap OS/runtime/cluster; Argo CD quản lý objects sau handoff. Trước bài tập ghi, xác định namespace, các object liên quan và cách khôi phục. Cleanup namespace không xóa các thay đổi cấp cluster như taint/label của Node hoặc PV/StorageClass. Không in giá trị Secret, kubeconfig hoặc private key vào bài nộp.

Đây là kế hoạch học; sau khi đo baseline đã thêm hai YAML nguồn cho [lab resource-budget](../../infrastructure/kubernetes/README.md#20-bài-lab-tài-nguyên-file-nguồn-nằm-trong-repo). Chưa apply namespace/LimitRange lên cluster, chưa chọn quota thật hoặc tạo runner triển khai. Khi chạy bài lab, bổ sung automation cạnh domain và giữ cả hướng dẫn chạy tay theo AGENTS.md.

## 4. Thứ tự các cụm thực hành

| Cụm | Bạn tự làm gì? | Kết quả cần tự giải thích |
|---|---|---|
| 0. Bản đồ cluster và YAML | Đọc node/version/taint, API resource scope; phân tích apiVersion/kind/metadata/spec/status trên object thật | Đang thao tác cluster nào; trường nào do mình khai báo, trường nào do controller cập nhật |
| 1. Ngân sách tài nguyên | Đọc Capacity/Allocatable/Allocated requests; viết LimitRange và ResourceQuota | Requests khác limits; tổng ngân sách namespace khác giới hạn từng container; quota không tự đặt trước máy/RAM |
| 2. Deployment và vòng đời Pod | Dùng ứng dụng HTTP giả, đọc ReplicaSet/Pod, scale và rollout/rollback trong lab | Controller giữ desired replicas; rollout được kiểm bằng trạng thái và endpoint thực |
| 3. Cấu hình và probes | ConfigMap/Secret với dữ liệu giả; readiness/liveness/startup probes | Không ready khác bị restart; đổi ConfigMap không mặc nhiên cập nhật mọi cách tiêu thụ cấu hình |
| 4. Service và DNS | Selector, port/targetPort, ClusterIP, EndpointSlice, DNS trong/cross namespace | Vì sao Service không có backend; phân biệt lỗi DNS, routing và ứng dụng |
| 5. NetworkPolicy và RBAC | Default deny/allow có kiểm soát; ServiceAccount/Role/RoleBinding và can-i | Allow hợp lệ đi qua, luồng/quyền ngoài phạm vi bị chặn; namespace riêng chưa đủ |
| 6. Scheduling | NodeSelector/affinity, taints/tolerations; đọc Pending/FailedScheduling | Scheduler chọn node theo ràng buộc; toleration cho phép chứ không ưu tiên đặt Pod |
| 7. Storage | PV/PVC/StorageClass, ghi file giả rồi tạo lại Pod, kiểm reclaim policy | PVC không thay thế backup; quyền truy cập và dữ liệu thuộc volume nào |
| 8. Truy cập HTTP | Làm bài về controller/Ingress và GatewayClass/Gateway/HTTPRoute | Tài nguyên API cần controller thực thi; đi theo một đường truy cập được chốt cho đồ án |
| 9. Packaging và mở rộng | Kustomize overlay, Helm values/render; đọc CRD/operator đã dùng | Render khác apply, CRD khác controller, release name/namespace phải đúng |
| 10. Vận hành và tài nguyên | Probes, metrics khi có Metrics Server, autoscaling có điều kiện, scheduling/availability | CPU usage khác requests; HPA cần dữ liệu và không tạo thêm capacity vật lý |
| 11. Lifecycle/recovery | Lab riêng: kubeadm upgrade, node maintenance, static Pods/etcd backup-restore có kiểm chứng | Trình tự thao tác, điểm gián đoạn, rollback và bằng chứng sau phục hồi |
| 12. Bài tổng hợp bấm giờ | Nhận yêu cầu và lỗi giả lập, tự tra tài liệu và sửa trong thời gian định trước | Đạt đúng tiêu chí bằng lệnh kiểm độc lập, không chỉ hết lỗi cú pháp |

CKA không chỉ kiểm viết manifest. Mỗi cụm đều dành thời gian cho quan sát, dự đoán và troubleshooting. Giới hạn bấm giờ của bài tập được đặt sau khi hiểu và làm đúng; không dùng tốc độ để thay cho hiểu hệ thống.

## 5. Cụm đầu: hiểu tài nguyên trước khi điền YAML

Tình huống đồ án: ba môi trường dùng chung hai worker, còn có Argo CD và Jenkins controller dự kiến. Cần chọn mức dùng tài nguyên có căn cứ, không chia đều RAM EC2 theo số namespace.

| Khái niệm | Câu hỏi nó trả lời |
|---|---|
| Capacity | Node báo có tổng cộng bao nhiêu tài nguyên? |
| Allocatable | Node công bố bao nhiêu tài nguyên có thể dành cho Pod? |
| Requests | Workload khai báo cần bao nhiêu; scheduler dựa vào khai báo này để xét đặt Pod |
| Limits | Mức giới hạn tài nguyên đã khai báo cho container; CPU và memory có cách thực thi khác nhau |
| ResourceQuota | Namespace được phép khai báo tổng tài nguyên/object đến mức nào? |
| LimitRange | Các ràng buộc/default nào áp dụng khi nhận Pod/container trong namespace? |

Nguồn: [Quản lý CPU/memory](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/), [ResourceQuota](https://kubernetes.io/docs/concepts/policy/resource-quotas/), [LimitRange](https://kubernetes.io/docs/concepts/policy/limit-range/).

**Bước mở đầu, chỉ đọc:** trong Termius của **EC2 control plane**, đọc node để xác nhận baseline trước khi viết các con số:

```bash
sudo kubectl --kubeconfig=/etc/kubernetes/admin.conf get nodes -o wide
```

Gửi toàn bộ bảng node, chưa apply tài nguyên mới. Các cột đầu tiên cần đọc là NAME, STATUS, ROLES, VERSION và INTERNAL-IP. Sau khi xem output, bước kế tiếp là đọc Allocatable và các requests đã được cấp cho Pod, rồi mới chọn cấu hình và tự viết từng phần manifest.

Các file chính thức dự kiến ở `gitops/platform/environments/`: `limit-ranges.yaml`, `resource-quotas.yaml`, `kustomization.yaml`. Chúng chưa được tạo; hai YAML trong [bài lab lịch sử](https://github.com/23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep/tree/346520423eab3ccb5181952348cdd9d8dde840a2/infrastructure/kubernetes/labs/resource-budget) chỉ dùng để học. AppProject hiện tại chỉ quản lý Namespace; policy thật cần AppProject/Application có quyền hẹp riêng. Chưa đưa Deployment/Service RAG vào bài này vì Phú còn sở hữu quyết định runtime/model/provider.

Tiêu chí cụm tài nguyên sẽ được kiểm trong lab: default thực sự xuất hiện trên Pod mới, Pod hợp lệ được nhận, yêu cầu vượt quota bị từ chối và cleanup đúng phạm vi. Sau đó cấu hình được review để đưa vào ba môi trường bằng GitOps.

Các tình huống cần phân biệt khi học:

- Quota hoặc LimitRange từ chối ở admission: có thể chưa có Pod được tạo; đọc lỗi tạo và Events của controller/ReplicaSet, không mặc định tìm một Pod Pending.
- Scheduler không tìm được node đủ requests: Pod đã tồn tại và thường Pending; đọc FailedScheduling cùng ràng buộc node.
- CPU bị giới hạn và memory vượt giới hạn không có cùng biểu hiện. Đọc trạng thái/container termination và metrics phù hợp trước khi kết luận.
- Sum quota không phải cam kết tài nguyên vật lý còn trống. LimitRange mặc định áp dụng khi nhận Pod mới; không mặc nhiên sửa cấu hình Pod đã chạy.

## 6. Cách ghi bằng chứng mà không sinh thêm nhiều tài liệu

Giữ lộ trình và tiêu chí tại file này. Hướng dẫn chạy thật vẫn ở README cạnh code; bản hướng dẫn chỉ sửa khi quy trình thay đổi. Mỗi bài ghi một mốc gọn vào checklist chung: ngày, namespace/lab/context, yêu cầu, lệnh đã chạy, output cần thiết, kết quả và cleanup còn thiếu. Không thêm Markdown audit cho mỗi lần thử, không đánh dấu đạt chỉ vì đã đọc bài hoặc có sẵn YAML.

Bài tập mới dùng dữ liệu giả; artifact/log lớn nằm ngoài Git hoặc artifact của run. Khi gặp lỗi, ghi câu giải thích nguyên nhân và bằng chứng phân biệt với các nguyên nhân khác. Bài tổng hợp đạt khi người học tự làm lại được và chứng minh kết quả, không chỉ khi người hướng dẫn đã sửa hộ.
