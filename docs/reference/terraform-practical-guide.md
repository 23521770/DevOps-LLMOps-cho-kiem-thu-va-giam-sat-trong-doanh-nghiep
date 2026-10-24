# Học Terraform qua hạ tầng AWS ba EC2 của đồ án

**Loại tài liệu:** bài học và code minh họa, chuyển vào reference ngày 22/10/2026. Khi vận hành, dùng [source Terraform và README](../../infrastructure/terraform/README.md), [danh mục lệnh](../../scripts/README.md) và [checklist chung](../evidence/README.md). Không chép cây `infra/` minh họa thành một hệ thống Terraform thứ hai.

**Đồng bộ ba môi trường — 20/10/2026:** [thiết kế dev/staging/production](../architecture/environments.md) yêu cầu ba app env có dữ liệu/quyền riêng. Ví dụ Terraform này chỉ tạo một foundation dùng chung, root `infra/environments/shared/`, tag `Environment=shared`, state key `nt548/shared/infrastructure.tfstate`. Không apply root này ba lần cho ba env. Nếu đã có state/key `lab`, phải kiểm kê và migration có review, không init key rỗng rồi tạo trùng. Chưa có bằng chứng đã apply trong repo.

**Ngày biên soạn:** 20/10/2026. **Trạng thái:** tài liệu học và thiết kế mẫu để review, chưa phải infrastructure đã triển khai.

**Đối chiếu triển khai 23/10:** ví dụ `infra/...` trong bài vẫn giữ để học; code thật nằm ở [infrastructure/terraform](../../infrastructure/terraform/README.md) và đã có evidence network/compute riêng. Bước cấu hình OS/bootstrap được giao [Ansible từ WSL](../engineering/infrastucture/ansible-bootstrap.md), không dùng Terraform provisioner cài Kubernetes. Cụm A đã có source/controller/template/preflight và kiểm offline; chưa có roles cấu hình hoặc kết quả chạy remote.

**Đối tượng:** sinh viên đã biết `init/plan/apply` và muốn hiểu cách thiết kế, chia module, quản lý state và vận hành Terraform theo nhóm.

Tài liệu này trả lời đầy đủ 10 task trong prompt được gửi. Các đường dẫn `infra/...` bên dưới là **cấu trúc đề xuất và code nằm trong tài liệu**, chưa được tạo thành thư mục infrastructure thật trong repository. Không chạy AWS provisioning, không cài Kubernetes hoặc công cụ deployment khác.

Quyết định đã chốt của nhóm là [ba EC2 tự dựng Kubernetes](../engineering/infrastucture/kubernetes-on-ec2.md), không dùng EKS. Terraform trong bài chỉ tạo/quản lý tài nguyên AWS. Network, instance sizing và quyền thực tế vẫn phải review theo [network design](../engineering/infrastucture/network-design.md) và [AWS constraints](../architecture/aws-account-constraints.md).

**Ví dụ thực hành chọn một profile cụ thể để code nối được với nhau:** một AZ; một public subnet chứa ba EC2; một private subnet chưa đặt workload, chưa có NAT. Đây là phương án lab minh họa, chưa thay quyết định network của nhóm. SSH/API chỉ cho một IP quản trị `/32`; node-to-node dùng private IP. Private subnet không có Internet trong ví dụ. Không có ALB, GPU, EKS hoặc paid managed database.

**Phiên bản đối chiếu:** Terraform **1.16.6**, AWS Provider **6.69.1**, kiểm tra ngày 20/10 qua [HashiCorp Releases](https://releases.hashicorp.com/terraform/1.16.6/) và [Terraform Registry API](https://registry.terraform.io/v1/providers/hashicorp/aws). Đây là bộ version của bài; không khẳng định mọi tổ hợp version khác đã được thử. Root dùng constraint `~> 1.16.0`, provider pin `= 6.69.1`; toolchain pin CLI 1.16.6.

## Cách đọc

1. [Phần 1 — Mental model](#phần-1--terraform-mental-model): file/module/state/graph.
2. [Phần 2 — Các cấu trúc repo](#phần-2--real-world-repository-structures): bốn cách tổ chức.
3. [Phần 3 — Cấu trúc đề xuất](#phần-3--recommended-project-structure): hai module, một foundation shared cho ba app env và bootstrap riêng.
4. [Phần 4 — Từng file và giá trị cấu hình](#phần-4--file-by-file-explanation): variables/locals/data/outputs, version và environment.
5. [Phần 5 — HCL đầy đủ](#phần-5--complete-terraform-implementation): tất cả file cho lab.
6. [Phần 6 — State/backend](#phần-6--state--backend-management): bootstrap S3, lock và migration.
7. [Phần 7 — Walkthrough](#phần-7--terraform-deployment-walkthrough): 12 bước, output mong đợi và lỗi.
8. [Phần 8 — Best practices](#phần-8--terraform-best-practices): nguyên nhân/hậu quả/cách sửa anti-pattern.
9. [Phần 9 — MVP và production](#phần-9--student-mvp-vs-production-evolution): khi nào nâng cấp cấu trúc.
10. [Phần 10 — Nguồn và trạng thái kiểm tra](#phần-10--reference-materials-và-trạng-thái-kiểm-tra).

## Phần 1 — Terraform Mental Model

### 1.1. Terraform thực sự làm gì?

Bạn mô tả trạng thái mong muốn bằng HCL. Terraform kết hợp cấu hình, state và thông tin provider đọc từ hệ thống để lập plan; apply thực hiện những thay đổi đã chọn. Provider là plugin hiểu API AWS. Terraform không suy “file đã chạy xong” như một shell script và không liên tục reconcile sau khi tiến trình kết thúc. Xem [provider requirements](https://developer.hashicorp.com/terraform/language/providers/requirements).

Ví dụ: `module.nodes["worker-1"].aws_instance.this` là địa chỉ logic trong Terraform; `i-...` là ID thật trên AWS. State lưu quan hệ giữa chúng. Nếu đổi tên logic mà không khai báo refactor, Terraform có thể hiểu đó là tài nguyên cũ bị bỏ và tài nguyên mới được thêm. [Purpose of state](https://developer.hashicorp.com/terraform/language/state/purpose).

```text
HCL + input values + provider selection
                 ↓
State mapping + provider reads từ AWS
                 ↓
Dependency graph + plan thay đổi
                 ↓
Review → apply → cập nhật state
```

State không thay thế code mong muốn; code không thay thế dữ liệu mapping. State cũng không phải backup filesystem của EC2. Ba loại “mã nguồn infrastructure”, “Terraform state” và “dữ liệu ứng dụng” cần cách bảo quản riêng.

### 1.2. Root module, child module và việc tách file

Một directory chứa các file `.tf` cấp trực tiếp là một module. Root module là directory Terraform đang chạy; child module chỉ được dùng khi root/parent gọi bằng `module`. Terraform không tự đi vào mọi thư mục con. Các `.tf` cùng module được đánh giá như một cấu hình, không chạy theo tên file. [Files and configuration](https://developer.hashicorp.com/terraform/language/files).

| Hành động | Thay đổi điều gì? | Điều không tự thay đổi |
|---|---|---|
| Chuyển VPC từ `main.tf` sang `network.tf` cùng directory | Cách người đọc tìm code | Resource address, graph và state boundary |
| Chuyển VPC vào child module và thêm module call | Ranh giới input/output và resource address | Không tự có state riêng |
| Tạo root `environments/prod` với backend key riêng | Đơn vị chạy và state boundary | Không tự có IAM/account isolation |

`main.tf`, `variables.tf`, `outputs.tf` là convention để người mới nhận repo dễ đọc; không phải tên bắt buộc cho các block đó. Các đuôi/tên đặc biệt như `.tfvars`, `.auto.tfvars`, `override.tf` có semantics riêng; không suy mọi tên file đều tùy ý. `providers.tf` và `versions.tf` tách phần **cấu hình provider** khỏi **yêu cầu version/source**.

### 1.3. Dependency graph và `depends_on`

Trong bài, `module.network.public_subnet_id` truyền vào `module.nodes` tạo dependency tự nhiên. Instance ID/AZ được truyền tới EBS attachment nên Terraform biết thứ tự tương ứng. Những node độc lập có thể được xử lý song song; thứ tự `vpc.tf` và `ec2.tf` không quyết định điều đó.

Không thêm `depends_on = [module.network]` cho mọi resource chỉ vì network “quan trọng”. Dùng dependency tường minh cho quan hệ hành vi không thể hiện qua expression, giải thích ngay tại block. Module-level `depends_on` quá rộng có thể làm nhiều giá trị unknown và plan khó review. [depends_on](https://developer.hashicorp.com/terraform/language/meta-arguments/depends_on), [module composition](https://developer.hashicorp.com/terraform/language/modules/develop/composition).

Graph chỉ biết các quan hệ được cấu hình; EC2 được tạo không bảo đảm mọi dịch vụ bên trong máy đã sẵn sàng. Kết quả apply cho bài này là hạ tầng AWS, không phải Kubernetes cluster hoạt động.

### 1.4. Bắt buộc, convention và lựa chọn của đồ án

| Loại | Ví dụ |
|---|---|
| Semantics bắt buộc | Reference hợp lệ; module inputs đúng type; provider schema; mỗi object thật có một binding Terraform được quản lý rõ |
| Convention giúp teamwork | `variables.tf`, `outputs.tf`, snake_case cho tên HCL; README cạnh module |
| Chính sách nhóm nên duyệt | Tách backend keys; review plan; không commit state/secrets; pin version |
| Lựa chọn riêng của ví dụ | Hai child modules; public lab một AZ; optional SSM; ba data EBS; không NAT |

Không có một cây thư mục phù hợp mọi công ty. Quy mô team, quyền thay đổi, lifecycle và tác động khi apply mới quyết định cách chia repo/state.

## Phần 2 — Real-world Repository Structures

### 2.1. Flat structure

```text
infra/
  main.tf
  variables.tf
  outputs.tf
  versions.tf
  providers.tf
```

Chạy `terraform "-chdir=infra" plan`: một root, thường một state. Dễ bắt đầu và theo dõi một graph nhỏ. Khi `main.tf` quá dài, nhiều người sửa cùng file và review lẫn network/compute thì khó bảo trì. Phù hợp bài thử nhỏ; không sai kỹ thuật chỉ vì chưa có `modules/`.

### 2.2. Resource-based structure

```text
infra/
  versions.tf
  providers.tf
  backend.tf
  variables.tf
  locals.tf
  vpc.tf
  subnets.tf
  routes.tf
  security-groups.tf
  ec2.tf
  iam.tf
  outputs.tf
```

Cách chạy và state vẫn như flat. Dễ tìm phần AWS cần sửa; không cần học module interfaces trước. Nhược điểm là các file dùng chung namespace và dễ reference chéo. Khi muốn dùng lại nhiều cụm cùng policy thì việc copy directory/code có thể trôi cấu hình. Phù hợp một môi trường nhỏ do một nhóm quản lý.

### 2.3. Module-based structure

```text
infra/
  main.tf
  variables.tf
  outputs.tf
  backend.tf
  modules/
    network/
    ec2-node/
```

Chạy ở `infra/`; root gọi children, toàn bộ tài nguyên của lần chạy nằm trong state root. Module gom một capability có contract, cho phép tái sử dụng và hạn chế knowledge mà caller cần biết. Đổi lại có lớp input/output và resource addresses dài hơn. Tránh tạo module một dòng cho từng AWS resource khi không có policy/reuse đáng kể. [Standard module structure](https://developer.hashicorp.com/terraform/language/modules/develop/structure).

### 2.4. Environment-based modular structure

```text
infra/
  modules/
    network/
    ec2-node/
  environments/
    lab/
    staging/
    prod/
  bootstrap/
```

Mỗi environment directory là một root được chạy độc lập, backend key/quyền rõ. Shared modules giảm copy logic. Đổi lại root wiring và version promotion cần được đồng bộ có kiểm soát. Đây là mẫu tổng quát khi có các deployment hạ tầng độc lập, không phải yêu cầu nhân ba cluster của đồ án. Bài chọn root `shared` cho **một foundation ba EC2 dùng chung**, còn ba app env dev/staging/production thuộc GitOps. Không chạy cùng cấu hình ba node ở ba state khác nhau.

| Cấu trúc | Bảo trì khi nhỏ | Reuse | Mở rộng môi trường | Chi phí quản lý cấu trúc |
|---|---|---|---|---|
| Flat | Dễ | Thấp | Dễ copy sai | Thấp |
| Resource-based | Dễ tìm theo thành phần | Thấp–vừa | Cần thêm state strategy | Thấp |
| Module-based | Tốt nếu contract có ý nghĩa | Tốt | Chưa tự tách môi trường | Vừa |
| Environment-based modular | Tốt nếu ít module và root rõ | Tốt | Rõ đơn vị chạy/state | Vừa; tăng nếu chia quá nhỏ |

`environments/` hoặc `live/` thường chứa root đang áp dụng; `modules/` chứa building blocks. `stacks/` có thể là convention nội bộ hoặc sản phẩm HCP Terraform Stacks với semantics riêng; không đồng nhất chúng chỉ vì cùng tên. Bài không yêu cầu HCP Terraform Stacks.

## Phần 3 — Recommended Project Structure

### 3.1. Cấu trúc chọn cho nhóm

Chọn **module-based với root foundation dùng chung**: `environments/shared` giữ network/ba EC2, hai child modules và bootstrap root riêng. Dev/staging/production là ba app env thật trên cluster này, không phải ba lần apply root EC2. Đây là lựa chọn cho đồ án, không phải “chuẩn enterprise duy nhất”.

```text
infra/                              # Cấu trúc đề xuất, chưa tạo trong repo
  .terraform-version                # Tool-version convention: 1.16.6
  .gitignore
  README.md
  bootstrap/                        # ROOT A: lifecycle backend
    versions.tf
    providers.tf
    variables.tf
    main.tf
    outputs.tf
    bootstrap.tfvars.example
    .terraform.lock.hcl             # init sinh; commit sau review
    backend.tf                      # chỉ thêm SAU bootstrap nếu migrate state
    backend.hcl.example             # cấu hình backend của ROOT A sau migration
  environments/
    shared/                         # ROOT B: một foundation, network + 3 EC2
      versions.tf
      providers.tf
      backend.tf
      variables.tf
      locals.tf
      data.tf
      network.tf
      security-groups.tf
      iam.tf
      main.tf
      outputs.tf
      backend.hcl.example
      shared.tfvars.example
      .terraform.lock.hcl           # init sinh; commit sau review
  modules/
    network/                        # CHILD: VPC/subnet/routing
      versions.tf
      variables.tf
      main.tf
      outputs.tf
      README.md
    ec2-node/                       # CHILD: một EC2 + disks
      versions.tf
      variables.tf
      main.tf
      outputs.tf
      README.md
```

`.terraform-version` là convention cho tool/version manager, không tự ép CLI đổi version. `required_version` mới là constraint Terraform kiểm tra. Mỗi root có lock file riêng; children local không cần mỗi nơi một backend.

### 3.2. Vì sao chỉ hai child modules?

| Phần | Quyết định | WHY | HOW | Trade-off |
|---|---|---|---|---|
| VPC/subnet/route | Module `network` | Các resource cùng tạo một miền network và có output rõ | Caller nhận VPC/subnet IDs | Một module có nhiều resource nhưng contract nhỏ |
| EC2 + data EBS | Module `ec2-node` | Ba máy dùng policy disk/metadata/tag giống nhau | Root gọi `for_each` theo node name | Tăng lớp abstraction; đổi policy module ảnh hưởng cả ba |
| Security group | Resource trực tiếp ở root | Chỉ hai role, rule gắn ngữ cảnh lab | File `security-groups.tf` | Chưa tái sử dụng rộng, nhưng review luồng dễ |
| IAM | Resource trực tiếp, optional | Chỉ một role SSM khi cần | `enable_ssm=false` mặc định | Chưa làm module IAM generic với nhiều knobs |
| S3 backend | Root `bootstrap` riêng | Sống lâu hơn lab và không phụ thuộc backend chưa tồn tại | Tạo bucket trước, migrate state sau | Cần bảo quản bootstrap state ngay từ đầu |

Khi có lần reuse thực sự, policy cần đóng gói hoặc owner/lifecycle khác, hãy tách module. File dài là tín hiệu xem lại cách tổ chức, không tự chứng minh cần state/module mới.

### 3.3. Module inputs/outputs, local/remote và version

Root truyền `module.network.public_subnet_id` và SG IDs vào module node. Child module biết **ID cần dùng**, không tự tìm network theo tên ẩn trong AWS. Root làm composition, giúp kiểm thử và thay network mà không viết lại compute module. Child output là giao diện, không phải cách tùy ý đọc private resource của module khác. [Outputs](https://developer.hashicorp.com/terraform/language/values/outputs).

- Local module: `source = "../../modules/ec2-node"`; version đi theo commit repo. Không thêm `version` cho local source.
- Registry module: pin version được xác minh trước khi dùng; `version` áp dụng cho registry source, không áp dụng mọi source URL.
- Git module: pin immutable commit/ref đã review; tag/branch có thể thay đổi tùy quyền repo.
- Provider lock file khóa provider selections/checksums, **không khóa remote module versions**. Module source/version phải review riêng. [Module configuration](https://developer.hashicorp.com/terraform/language/modules/configuration), [dependency lock file](https://developer.hashicorp.com/terraform/language/files/dependency-lock).

MVP dùng hai local modules để nhìn được toàn bộ policy. Có thể nghiên cứu module cộng đồng sau khi hiểu code; không bọc thêm một module chỉ để chuyển nguyên mọi input sang một module khác.

### 3.4. State boundary và naming/tagging

ROOT A giữ bucket/versioning/encryption/public-access/TLS policy. ROOT B giữ network, SG, EC2, EBS attachments và IAM tùy chọn. Cùng một lab do cùng nhóm thay đổi nên chưa cần một state riêng cho từng VPC/subnet/EC2. State separation dựa vào quyền, lifecycle và phạm vi rủi ro của lần apply; child module không tự tạo boundary đó.

Tên HCL dùng `snake_case`; node keys `cp-1`, `worker-1`, `worker-2` giữ ổn định. AWS `Name` dùng `${project}-shared-${node}`; resources phải có Project, Environment, Owner và ManagedBy khi hỗ trợ tags. Tag giúp inventory/cost, không thay thế IAM hay state binding. Không đặt secrets trong tag.

Khi đổi root resource thành child module, giữ mapping bằng `moved` nếu vẫn trong cùng state; review plan trước apply. Di chuyển giữa **hai state** là bài toán migration khác, không giải quyết chỉ bằng đổi đường dẫn module. [Module refactoring](https://developer.hashicorp.com/terraform/language/modules/develop/refactoring).

Ví dụ độc lập để hiểu address migration, chỉ dùng khi địa chỉ cũ thật sự tồn tại:

```hcl
# infra/environments/shared/moved.tf — ví dụ refactor, KHÔNG thêm vào cấu hình mới tinh
moved {
  from = aws_instance.cp
  to   = module.nodes["cp-1"].aws_instance.this
}
```

## Phần 4 — File-by-File Explanation

### 4.1. Trách nhiệm từng file

| File | Vai trò | Lưu ý |
|---|---|---|
| `versions.tf` | CLI constraint, provider source/version | Root pin bộ đã thử; child khai báo compatibility |
| `providers.tf` | Region, account guard, default tags | Credentials qua chain; không access key trong HCL |
| `backend.tf` | Chọn backend S3 | Không tham chiếu input variable/resource trong backend block |
| `variables.tf` | Public inputs, types, validation | Đưa ra những gì caller cần quyết định |
| `locals.tf` | Tên, tags, role map, giá trị tính từ inputs | Không phải input có thể override bằng tfvars |
| `data.tf` | Đọc AMI, Key Pair và partition | Data source vẫn có thể cần API/quyền trong plan |
| `network.tf` | Root gọi module network | VPC CIDR và subnet IDs nối với compute |
| `security-groups.tf` | Rule theo vai trò node/admin | Một ownership style; không trộn inline và standalone rules cùng SG |
| `iam.tf` | SSM role/profile tùy chọn | Không cấp quyền ứng dụng/Bedrock theo mặc định |
| `main.tf` của foundation shared | Composition cho ba node | Không cần gom mọi resource vào đây |
| `main.tf` của child | Implementation capability | Caller dùng inputs/outputs, không truy cập internals |
| `outputs.tf` | Handoff IDs/IPs | Không xuất credentials/private keys |
| `*.tfvars.example` | Mẫu dữ liệu phải điền | Không tự nạp vì còn đuôi `.example` |
| `backend.hcl.example` | Backend location/account guard | Không phải file input cho `var.*` |
| `.terraform.lock.hcl` | Provider selections/checksums | Commit sau review; không sửa tay hash |
| `.terraform/` | Cache/init metadata | Không commit, không chia sẻ như source |

### 4.2. Variables, tfvars và locals

`variable` định nghĩa contract; `shared.tfvars` cung cấp giá trị cho root. Child chỉ nhận inputs qua module call, không tự đọc file tfvars của root. Locals dùng cho tên/tags suy ra, tránh bắt caller nhập cả `name_prefix`, `environment_tag`, `resource_prefix` có thể tính từ cùng dữ liệu.

Với CLI local, các nguồn giá trị có precedence: default < `TF_VAR_*` < `terraform.tfvars` < `terraform.tfvars.json` < `*.auto.tfvars`/`*.auto.tfvars.json` theo thứ tự tên < `-var`/`-var-file` theo thứ tự truyền. Bài dùng **`-var-file=shared.tfvars` rõ ràng**. Không đặt đồng thời dev/prod `.auto.tfvars` trong một directory. [Input variables](https://developer.hashicorp.com/terraform/language/values/variables), [locals](https://developer.hashicorp.com/terraform/language/values/locals).

`shared` là local cố định biểu diễn nền hạ tầng dùng chung; không phải app environment. Không có biến `environment=prod` để đổi tên state/nodes thành production. Ba app env dùng overlays và credentials/data riêng trong GitOps. Instance types là dữ liệu trong `nodes` của environment; ví dụ không chọn thay người dùng. Đổi giá trị tfvars không tự chuyển backend key.

### 4.3. Data sources, AMI và output

Data source đọc thông tin từ provider; nó không biến một object ngoài Terraform thành managed resource. Bài dùng Ubuntu 24.04 amd64 trong commercial AWS partition, owner Canonical `099720109477`. Nếu muốn ARM thì phải đổi AMI filter và xác minh instance architecture cùng lúc. [Canonical: tìm Ubuntu AMI](https://ubuntu.com/aws/docs/aws-how-to/instances/find-ubuntu-images/).

`ubuntu_ami_id=null` giúp khám phá image mới nhất, nhưng **không ổn định giữa hai thời điểm**. Sau khi chọn AMI, ghi ID vào tfvars để pin cho vòng đời lab; AMI thay đổi có thể làm Terraform đề xuất thay instance. AMI ID là theo region; không lấy một ID ở region khác. [Data sources](https://developer.hashicorp.com/terraform/language/data-sources).

Output root tạo map node name → instance ID/private/public IP/data-volume ID. Nó là handoff cho inventory/kiểm tra, không xác nhận OS service đã chạy. `sensitive=true` chỉ che một số hiển thị; output/state vẫn cần quản lý quyền. [Outputs](https://developer.hashicorp.com/terraform/language/values/outputs).

### 4.4. `for_each`, `count` và `dynamic`

| Công cụ | Dùng trong bài | Vì sao |
|---|---|---|
| `for_each` | Ba node và hai SG role | Key có ý nghĩa, giữ address khi thêm/xóa phần tử khác |
| `count` | AMI discovery hoặc optional SSM | 0/1 có semantics rõ; không dùng index cho danh tính node |
| `dynamic` | Không cần trong implementation chính | Standalone SG rule resources đã đủ dễ review |

Với `count` trên danh sách người dùng chỉnh thứ tự, index `[1]` có thể gắn với node khác sau khi xóa phần tử đầu. Với `for_each`, đổi key cũng là thay identity; không tự đổi key đã apply. Keys cần biết khi plan; tránh dùng ID chỉ xuất hiện sau apply làm keys. [for_each](https://developer.hashicorp.com/terraform/language/meta-arguments/for_each), [count](https://developer.hashicorp.com/terraform/language/meta-arguments/count).

`dynamic` sinh **nested blocks**, không sinh resource/module tùy ý và không thay thế `for_each` trên resource. Ví dụ sau minh họa một alternative trong `infra/environments/shared/security-groups.tf`, **không chép cùng implementation chính**:

```hcl
resource "aws_security_group" "dynamic_example" {
  name_prefix = "${local.name_prefix}-example-"
  vpc_id      = module.network.vpc_id
  dynamic "ingress" {
    for_each = toset([22, 6443])
    content {
      description = "Administrator access example"
      from_port   = ingress.value
      to_port     = ingress.value
      protocol    = "tcp"
      cidr_blocks = [var.admin_ipv4_cidr]
    }
  }
}
```

Nhiều nested blocks giống nhau mới đáng cân nhắc dynamic; nếu vòng lặp làm người review không nhìn thấy policy thì explicit resources dễ hiểu hơn. [Dynamic blocks](https://developer.hashicorp.com/terraform/language/expressions/dynamic-blocks).

## Phần 5 — Complete Terraform Implementation

### 5.1. Điều kiện và phạm vi code

Các block sau ghép thành cấu hình hoàn chỉnh khi điền đúng account/region/AZ/key pair/instance types và quyền AWS. Chưa có dữ liệu account thực thì chưa gọi đây là deployment đã được chứng minh. Các placeholder trong `.example` phải thay trước plan.

- Ba node nằm trong public subnet minh họa; private subnet đang trống, không có NAT/default Internet route.
- Node-to-node cho phép mọi protocol **chỉ giữa hai SG role của lab** để tránh chọn CNI/port matrix trong bài Terraform. Đây là đánh đổi lab, cần thu hẹp sau khi pin network design; không phải policy production tối thiểu.
- Inbound Internet không mở rộng: chỉ một admin IPv4 `/32` cho SSH và control-plane API. API rule chưa có nghĩa Kubernetes đã cài/chạy.
- Outbound IPv4 mở cho lab. SG không thay thế application auth; không đưa database/admin UI thành public.
- Dùng Key Pair **đã tồn tại**, chỉ tham chiếu tên; không tạo `tls_private_key` hoặc ghi private key vào state.
- IMDSv2 bắt buộc, hop limit 1 là policy lab; không coi nó là giải pháp IAM isolation theo Pod đã hoàn thiện. SSM optional chỉ gắn role/profile; agent/network vẫn phải đáp ứng ngoài phạm vi code.
- Mỗi node có root EBS và một data EBS riêng: mẫu ba máy tạo tổng **sáu EBS volumes**. Data volume chỉ attach, không format/mount; không phải PV tự động. Device path trên Nitro có thể hiện dạng NVMe. [EBS volumes](https://docs.aws.amazon.com/ebs/latest/userguide/ebs-volumes.html).

### 5.2. Child module `network`

#### `infra/modules/network/versions.tf`

```hcl
terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 6.0, < 7.0"
    }
  }
}
```

#### `infra/modules/network/variables.tf`

```hcl
variable "name" { type = string }
variable "vpc_cidr" { type = string }
variable "public_cidr" { type = string }
variable "private_cidr" { type = string }
variable "availability_zone" { type = string }
variable "tags" { type = map(string) }
```

#### `infra/modules/network/main.tf`

```hcl
resource "aws_vpc" "this" {
  cidr_block           = var.vpc_cidr
  enable_dns_support   = true
  enable_dns_hostnames = true
  tags                 = merge(var.tags, { Name = "${var.name}-vpc" })
}

resource "aws_subnet" "public" {
  vpc_id                  = aws_vpc.this.id
  availability_zone       = var.availability_zone
  cidr_block              = var.public_cidr
  map_public_ip_on_launch = false
  tags                    = merge(var.tags, { Name = "${var.name}-public" })
}

resource "aws_subnet" "private" {
  vpc_id            = aws_vpc.this.id
  availability_zone = var.availability_zone
  cidr_block        = var.private_cidr
  tags              = merge(var.tags, { Name = "${var.name}-private" })
}

resource "aws_internet_gateway" "this" {
  vpc_id = aws_vpc.this.id
  tags   = merge(var.tags, { Name = "${var.name}-igw" })
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.this.id
  tags   = merge(var.tags, { Name = "${var.name}-public-rt" })
}

resource "aws_route" "internet" {
  route_table_id         = aws_route_table.public.id
  destination_cidr_block = "0.0.0.0/0"
  gateway_id             = aws_internet_gateway.this.id
}

resource "aws_route_table_association" "public" {
  subnet_id      = aws_subnet.public.id
  route_table_id = aws_route_table.public.id
}

resource "aws_route_table" "private" {
  vpc_id = aws_vpc.this.id
  tags   = merge(var.tags, { Name = "${var.name}-private-rt" })
}

resource "aws_route_table_association" "private" {
  subnet_id      = aws_subnet.private.id
  route_table_id = aws_route_table.private.id
}
```

#### `infra/modules/network/outputs.tf`

```hcl
output "vpc_id" { value = aws_vpc.this.id }
output "public_subnet_id" { value = aws_subnet.public.id }
output "private_subnet_id" { value = aws_subnet.private.id }
```

WHY: VPC/subnet/routing cùng một capability. `map_public_ip_on_launch=false` không làm subnet thành private: routing quyết định loại subnet; module node chủ động yêu cầu public IP. Private route table chỉ có local route mặc định, không giả vờ có egress. [AWS subnet addressing](https://docs.aws.amazon.com/vpc/latest/userguide/subnet-public-ip.html).

### 5.3. Child module `ec2-node`

#### `infra/modules/ec2-node/versions.tf`

```hcl
terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 6.0, < 7.0"
    }
  }
}
```

#### `infra/modules/ec2-node/variables.tf`

```hcl
variable "name" { type = string }
variable "ami_id" { type = string }
variable "instance_type" { type = string }
variable "subnet_id" { type = string }
variable "security_group_ids" { type = list(string) }
variable "key_name" { type = string }
variable "root_volume_gib" { type = number }
variable "data_volume_gib" { type = number }
variable "tags" { type = map(string) }
variable "instance_profile_name" {
  type    = string
  default = null
}
```

#### `infra/modules/ec2-node/main.tf`

```hcl
resource "aws_instance" "this" {
  ami                         = var.ami_id
  instance_type               = var.instance_type
  subnet_id                   = var.subnet_id
  vpc_security_group_ids      = var.security_group_ids
  associate_public_ip_address = true
  key_name                    = var.key_name
  iam_instance_profile        = var.instance_profile_name

  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
  }

  root_block_device {
    volume_type           = "gp3"
    volume_size           = var.root_volume_gib
    encrypted             = true
    delete_on_termination = true
  }

  tags        = merge(var.tags, { Name = var.name })
  volume_tags = merge(var.tags, { Name = "${var.name}-root" })
}

resource "aws_ebs_volume" "data" {
  availability_zone = aws_instance.this.availability_zone
  type              = "gp3"
  size              = var.data_volume_gib
  encrypted         = true
  tags              = merge(var.tags, { Name = "${var.name}-data" })
}

resource "aws_volume_attachment" "data" {
  device_name = "/dev/sdf"
  volume_id   = aws_ebs_volume.data.id
  instance_id = aws_instance.this.id
}
```

#### `infra/modules/ec2-node/outputs.tf`

```hcl
output "instance_id" { value = aws_instance.this.id }
output "private_ip" { value = aws_instance.this.private_ip }
output "public_ip" { value = aws_instance.this.public_ip }
output "data_volume_id" { value = aws_ebs_volume.data.id }
```

WHY: cùng policy IMDS/disk/tag cho ba máy. Data EBS lấy AZ từ instance để cùng AZ. Root disk được xóa theo instance; data EBS là resource độc lập nên có thể tồn tại khi chỉ thay instance, nhưng **vẫn bị xóa khi destroy cả root configuration**. Không dùng `force_detach` để ép một disk đang ghi dữ liệu; khi đã có workload, cần quy trình tháo/mount/backup riêng.

### 5.4. Lab root: version, backend và provider

#### `infra/environments/shared/versions.tf`

```hcl
terraform {
  required_version = "~> 1.16.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "= 6.69.1"
    }
  }
}
```

#### `infra/environments/shared/backend.tf`

```hcl
terraform {
  backend "s3" {}
}
```

#### `infra/environments/shared/providers.tf`

```hcl
provider "aws" {
  region              = var.aws_region
  allowed_account_ids = [var.aws_account_id]
  default_tags {
    tags = local.common_tags
  }
}
```

Source/version xác định plugin; provider config xác định account/region/default tags. `allowed_account_ids` giúp chặn gọi sai account; backend có guard riêng vì backend khởi tạo độc lập với provider. Không ghi profile/access key trong code; cả backend/provider dùng credential chain đã chuẩn bị.

### 5.5. Lab root: inputs, locals và data

#### `infra/environments/shared/variables.tf`

```hcl
variable "aws_region" { type = string }
variable "availability_zone" { type = string }
variable "aws_account_id" {
  type = string
  validation {
    condition     = can(regex("^[0-9]{12}$", var.aws_account_id))
    error_message = "Use the reviewed 12-digit AWS account ID."
  }
}
variable "project" {
  type    = string
  default = "nt548-llmops"
}
variable "owner" { type = string }
variable "admin_ipv4_cidr" {
  type = string
  validation {
    condition     = can(cidrnetmask(var.admin_ipv4_cidr)) && endswith(var.admin_ipv4_cidr, "/32")
    error_message = "Use a reviewed IPv4 /32, not an Internet-wide CIDR."
  }
}
variable "ssh_key_name" { type = string }
variable "vpc_cidr" {
  type    = string
  default = "10.50.0.0/16"
}
variable "public_cidr" {
  type    = string
  default = "10.50.0.0/24"
}
variable "private_cidr" {
  type    = string
  default = "10.50.1.0/24"
}
variable "ubuntu_ami_id" {
  type    = string
  default = null
  validation {
    condition     = var.ubuntu_ami_id == null ? true : can(regex("^ami-[0-9a-f]+$", var.ubuntu_ami_id))
    error_message = "Use null for discovery or a verified AMI ID."
  }
}
variable "enable_ssm" {
  type    = bool
  default = false
}
variable "nodes" {
  type = map(object({
    role            = string
    instance_type   = string
    root_volume_gib = number
    data_volume_gib = number
  }))
  validation {
    condition = (
      toset(keys(var.nodes)) == toset(["cp-1", "worker-1", "worker-2"]) &&
      alltrue([for n in values(var.nodes) : contains(["control-plane", "worker"], n.role)]) &&
      length([for n in values(var.nodes) : n if n.role == "control-plane"]) == 1 &&
      var.nodes["cp-1"].role == "control-plane" &&
      alltrue([for n in values(var.nodes) : n.root_volume_gib >= 8 && n.data_volume_gib >= 1])
    )
    error_message = "Use cp-1 as one control plane, worker-1/worker-2 as two workers, and valid disk sizes."
  }
}
```

#### `infra/environments/shared/locals.tf`

```hcl
locals {
  environment = "shared"
  name_prefix = "${var.project}-${local.environment}"
  common_tags = {
    Project     = var.project
    Environment = local.environment
    Owner       = var.owner
    ManagedBy   = "Terraform"
  }
  roles = toset(["control-plane", "worker"])
  node_links = {
    for pair in setproduct(local.roles, local.roles) :
    "${pair[0]}-to-${pair[1]}" => { from = pair[0], to = pair[1] }
  }
  ami_id = var.ubuntu_ami_id != null ? var.ubuntu_ami_id : data.aws_ami.ubuntu[0].id
}
```

#### `infra/environments/shared/data.tf`

```hcl
data "aws_partition" "current" {}
data "aws_key_pair" "existing" {
  key_name = var.ssh_key_name
}
data "aws_ami" "ubuntu" {
  count       = var.ubuntu_ami_id == null ? 1 : 0
  most_recent = true
  owners      = ["099720109477"]
  filter {
    name   = "name"
    values = ["ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-*"]
  }
  filter {
    name   = "architecture"
    values = ["x86_64"]
  }
  filter {
    name   = "virtualization-type"
    values = ["hvm"]
  }
  filter {
    name   = "root-device-type"
    values = ["ebs"]
  }
}
```

Node validation giữ ba key và một control plane. `owner`, instance types và disk sizes là input thật; không tạo hàng chục biến cho các constant chỉ có một giá trị hợp lý trong module này. Root disk tối thiểu trong validation chỉ là guard kỹ thuật của ví dụ, không phải kết quả sizing cho LLMOps.

### 5.6. Lab root: network, security và optional IAM

#### `infra/environments/shared/network.tf`

```hcl
module "network" {
  source            = "../../modules/network"
  name              = local.name_prefix
  vpc_cidr          = var.vpc_cidr
  public_cidr       = var.public_cidr
  private_cidr      = var.private_cidr
  availability_zone = var.availability_zone
  tags              = local.common_tags
}
```

#### `infra/environments/shared/security-groups.tf`

```hcl
resource "aws_security_group" "nodes" {
  for_each    = local.roles
  name_prefix = "${local.name_prefix}-${each.key}-"
  description = "Lab ${each.key} nodes"
  vpc_id      = module.network.vpc_id
  tags        = { Name = "${local.name_prefix}-${each.key}-sg" }
}

resource "aws_vpc_security_group_ingress_rule" "admin_ssh" {
  for_each          = local.roles
  security_group_id = aws_security_group.nodes[each.key].id
  description       = "SSH from reviewed administrator IP"
  ip_protocol       = "tcp"
  from_port         = 22
  to_port           = 22
  cidr_ipv4         = var.admin_ipv4_cidr
}

resource "aws_vpc_security_group_ingress_rule" "admin_api" {
  security_group_id = aws_security_group.nodes["control-plane"].id
  description       = "API from reviewed administrator IP"
  ip_protocol       = "tcp"
  from_port         = 6443
  to_port           = 6443
  cidr_ipv4         = var.admin_ipv4_cidr
}

resource "aws_vpc_security_group_ingress_rule" "node_links" {
  for_each                     = local.node_links
  security_group_id            = aws_security_group.nodes[each.value.to].id
  referenced_security_group_id = aws_security_group.nodes[each.value.from].id
  description                  = "Lab node-to-node connectivity"
  ip_protocol                  = "-1"
}

resource "aws_vpc_security_group_egress_rule" "internet" {
  for_each          = local.roles
  security_group_id = aws_security_group.nodes[each.key].id
  description       = "Lab outbound IPv4"
  ip_protocol       = "-1"
  cidr_ipv4         = "0.0.0.0/0"
}
```

#### `infra/environments/shared/iam.tf`

```hcl
resource "aws_iam_role" "ssm" {
  count       = var.enable_ssm ? 1 : 0
  name_prefix = "${local.name_prefix}-ssm-"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ec2.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}
resource "aws_iam_role_policy_attachment" "ssm" {
  count      = var.enable_ssm ? 1 : 0
  role       = aws_iam_role.ssm[0].name
  policy_arn = "arn:${data.aws_partition.current.partition}:iam::aws:policy/AmazonSSMManagedInstanceCore"
}
resource "aws_iam_instance_profile" "ssm" {
  count       = var.enable_ssm ? 1 : 0
  name_prefix = "${local.name_prefix}-ssm-"
  role        = aws_iam_role.ssm[0].name
}
```

SG dùng standalone ingress/egress rule resources; không thêm inline ingress/egress vào cùng SG. Với `enable_ssm=false`, không tạo IAM role/profile/attachment. Nếu bật, caller cần cả quyền tạo IAM và `iam:PassRole` cho đúng role; policy SSM không cấp quyền app gọi model/ECR tùy ý.

### 5.7. Lab root: ba node và outputs

#### `infra/environments/shared/main.tf`

```hcl
module "nodes" {
  for_each              = var.nodes
  source                = "../../modules/ec2-node"
  name                  = "${local.name_prefix}-${each.key}"
  ami_id                = local.ami_id
  instance_type         = each.value.instance_type
  subnet_id             = module.network.public_subnet_id
  security_group_ids    = [aws_security_group.nodes[each.value.role].id]
  key_name              = data.aws_key_pair.existing.key_name
  instance_profile_name = try(aws_iam_instance_profile.ssm[0].name, null)
  root_volume_gib       = each.value.root_volume_gib
  data_volume_gib       = each.value.data_volume_gib
  tags                  = merge(local.common_tags, { Role = each.value.role, Node = each.key })
}
```

#### `infra/environments/shared/outputs.tf`

```hcl
output "vpc_id" { value = module.network.vpc_id }
output "subnet_ids" {
  value = {
    public  = module.network.public_subnet_id
    private = module.network.private_subnet_id
  }
}
output "selected_ami_id" { value = local.ami_id }
output "nodes" {
  value = {
    for key, node in module.nodes : key => {
      instance_id    = node.instance_id
      private_ip     = node.private_ip
      public_ip      = node.public_ip
      data_volume_id = node.data_volume_id
    }
  }
}
```

Root gọi cùng child module ba lần bằng `for_each`. SG ID nhận từ root theo role, subnet ID nhận qua output network: đây là module composition thực tế, không lookup tên SG/VPC ngầm trong child.

### 5.8. Hai file cấu hình phải điền

#### `infra/environments/shared/shared.tfvars.example`

```hcl
aws_region        = "REPLACE_WITH_REGION"
availability_zone = "REPLACE_WITH_AZ_IN_THAT_REGION"
aws_account_id    = "000000000000"
owner             = "group5-lan"
admin_ipv4_cidr   = "203.0.113.10/32"
ssh_key_name      = "REPLACE_WITH_EXISTING_KEY_PAIR"
ubuntu_ami_id     = null
enable_ssm        = false
nodes = {
  cp-1 = {
    role            = "control-plane"
    instance_type   = "REPLACE_WITH_REVIEWED_X86_64_TYPE"
    root_volume_gib = 20
    data_volume_gib = 10
  }
  worker-1 = {
    role            = "worker"
    instance_type   = "REPLACE_WITH_REVIEWED_X86_64_TYPE"
    root_volume_gib = 20
    data_volume_gib = 10
  }
  worker-2 = {
    role            = "worker"
    instance_type   = "REPLACE_WITH_REVIEWED_X86_64_TYPE"
    root_volume_gib = 20
    data_volume_gib = 10
  }
}
```

`203.0.113.10/32` là IP tài liệu, không phải IP thật của nhóm. Disk sizes chỉ để minh họa; phải đo và tính tiền trước khi dùng. Thay `REPLACE...`, account ID, admin IP/key pair và kiểm tra AMI/instance cùng architecture; không dùng các placeholder để apply.

#### `infra/environments/shared/backend.hcl.example`

```hcl
bucket              = "REPLACE_WITH_UNIQUE_STATE_BUCKET"
key                 = "nt548/shared/infrastructure.tfstate"
region              = "REPLACE_WITH_REGION"
encrypt             = true
use_lockfile        = true
allowed_account_ids = ["000000000000"]
```

`key` là đường object state, không phải AWS access key. Giữ nó ổn định cho cùng root/lifecycle; không đổi key để “sửa lỗi” vì có thể vô tình tạo một state trống.

### 5.9. `.gitignore` và module README đề xuất

Nội dung cho `infra/.gitignore` khi thực sự tạo infrastructure code:

```gitignore
.terraform/
*.tfstate
*.tfstate.*
*.tfplan
*.tfplan.json
crash.log
crash.*.log
*.tfvars
*.auto.tfvars
!*.tfvars.example
backend*.hcl
!backend.hcl.example
*.pem
*.key
```

Giữ `.terraform.lock.hcl` trong Git. `.gitignore` không gỡ file đã được track; trước khi triển khai, kiểm tra `git ls-files` và xử lý riêng bất kỳ secret nào đã lộ, không giả định thêm ignore là đủ.

README của `modules/network` ghi inputs/CIDR/routing/no-NAT/outputs; README của `ec2-node` ghi public IP policy, architecture, key pair, root/data disk lifecycle, outputs và phần không làm. README root ghi account/region/backend/lệnh chuẩn/chi phí/owner và giới hạn lab. Tài liệu contract quan trọng hơn việc tạo đủ tên file README mà không có nội dung.

## Phần 6 — State & Backend Management

### 6.1. Local state, remote state và lock

Local state nằm trên máy chạy Terraform; khi hai người có hai bản khác nhau, cùng code vẫn có thể gây kế hoạch sai hoặc tạo trùng. Remote backend cho cả nhóm một nơi lưu chung; lock ngăn các thao tác ghi state cạnh tranh. Lock không thay PR review, không ngăn người khác đổi AWS Console và không khóa mọi state của account. [State purpose](https://developer.hashicorp.com/terraform/language/state/purpose), [state locking](https://developer.hashicorp.com/terraform/language/state/locking).

S3 backend trong bài dùng versioning, encryption, TLS, hạn chế public access và `use_lockfile=true`. Native S3 lockfile hiện được hỗ trợ; DynamoDB locking đã được đánh dấu deprecated trong tài liệu backend, không thêm DynamoDB chỉ để làm theo tutorial cũ. Quyền tối thiểu gồm ListBucket phù hợp, Get/Put state; Get/Put/Delete **lock object**. Phân quyền state và lock paths đúng backend key. [S3 backend](https://developer.hashicorp.com/terraform/language/backend/s3).

Encryption bảo vệ dữ liệu lưu trữ; IAM quyết định ai đọc được. Versioning hỗ trợ recovery nhưng vẫn cần biết đúng state lineage và tài nguyên thật. `sensitive=true` không bảo đảm dữ liệu biến mất khỏi state/plan. Saved plans và JSON output có thể chứa secrets: không đưa raw files lên public CI artifact. [Sensitive data](https://developer.hashicorp.com/terraform/language/manage-sensitive-data).

### 6.2. Bootstrap backend không gây vòng lặp

Trình tự: ROOT A chưa khai báo backend S3 → chạy local state để tạo bucket → cấu hình backend của ROOT B → tùy chọn migrate state ROOT A sang key riêng trong bucket đã tồn tại. Không reference bucket resource của lần chạy chưa bắt đầu vào backend đang init.

Code đầy đủ ROOT A lúc khởi tạo:

#### `infra/bootstrap/versions.tf`

```hcl
terraform {
  required_version = "~> 1.16.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "= 6.69.1"
    }
  }
}
```

#### `infra/bootstrap/providers.tf`

```hcl
provider "aws" {
  region              = var.aws_region
  allowed_account_ids = [var.aws_account_id]
  default_tags {
    tags = { Project = "nt548-llmops", Environment = "bootstrap", ManagedBy = "Terraform" }
  }
}
```

#### `infra/bootstrap/variables.tf`

```hcl
variable "aws_region" { type = string }
variable "aws_account_id" {
  type = string
  validation {
    condition     = can(regex("^[0-9]{12}$", var.aws_account_id))
    error_message = "Use the reviewed AWS account ID."
  }
}
variable "state_bucket_name" {
  type = string
  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$", var.state_bucket_name))
    error_message = "Use an AWS-compliant globally unique bucket name."
  }
}
```

#### `infra/bootstrap/main.tf`

```hcl
resource "aws_s3_bucket" "state" {
  bucket        = var.state_bucket_name
  force_destroy = false
  lifecycle {
    prevent_destroy = true
  }
}
resource "aws_s3_bucket_versioning" "state" {
  bucket = aws_s3_bucket.state.id
  versioning_configuration { status = "Enabled" }
}
resource "aws_s3_bucket_server_side_encryption_configuration" "state" {
  bucket = aws_s3_bucket.state.id
  rule {
    apply_server_side_encryption_by_default { sse_algorithm = "AES256" }
  }
}
resource "aws_s3_bucket_public_access_block" "state" {
  bucket                  = aws_s3_bucket.state.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}
resource "aws_s3_bucket_policy" "tls" {
  bucket = aws_s3_bucket.state.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "DenyInsecureTransport"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource  = [aws_s3_bucket.state.arn, "${aws_s3_bucket.state.arn}/*"]
      Condition = { Bool = { "aws:SecureTransport" = "false" } }
    }]
  })
}
```

#### `infra/bootstrap/outputs.tf`

```hcl
output "state_bucket_name" { value = aws_s3_bucket.state.id }
output "state_bucket_arn" { value = aws_s3_bucket.state.arn }
```

#### `infra/bootstrap/bootstrap.tfvars.example`

```hcl
aws_region        = "REPLACE_WITH_REGION"
aws_account_id    = "000000000000"
state_bucket_name = "REPLACE_WITH_GLOBALLY_UNIQUE_LOWERCASE_NAME"
```

`prevent_destroy=true` là chốt tránh vô tình destroy backend; không phải backup và không bảo vệ trước người có quyền xóa trực tiếp trên AWS. `force_destroy=false` tránh tự dọn mọi object. TLS policy chỉ deny transport không an toàn, không tự grant quyền người vận hành. SSE-S3 `AES256` là lựa chọn đơn giản của ví dụ; KMS riêng thêm quản lý key/quyền/chi phí và chỉ chọn nếu có yêu cầu. [Lifecycle](https://developer.hashicorp.com/terraform/language/meta-arguments/lifecycle).

Bootstrap còn local state thì chỉ một owner ghi, lưu backup có kiểm soát quyền ngay; không gửi state qua chat hoặc commit vào Git. Sau bucket đã tạo, ROOT B dùng key `nt548/shared/infrastructure.tfstate`.

### 6.3. Migration state ROOT A sau bootstrap

Chỉ sau khi bucket tồn tại và đã lưu backup state, thêm file sau vào **ROOT A**, không thêm trước lần bootstrap đầu:

```hcl
# infra/bootstrap/backend.tf — bổ sung SAU khi bucket đã tạo
terraform {
  backend "s3" {}
}
```

Tạo `infra/bootstrap/backend.hcl` theo mẫu ROOT B nhưng dùng key **`nt548/bootstrap/terraform.tfstate`**, không dùng key foundation shared. Sau đó chạy:

```powershell
terraform "-chdir=infra/bootstrap" init -migrate-state -backend-config=backend.hcl
terraform "-chdir=infra/bootstrap" plan -var-file=bootstrap.tfvars
```

Review prompt migration và xác nhận state đã ở đúng key; plan sau migration phải không đề xuất tạo lại bucket. `-reconfigure` chỉ đổi cấu hình backend, không thay thế bước copy/migrate state khi cần. Không dùng `-force-copy` để bỏ qua kiểm tra. [Backend configuration](https://developer.hashicorp.com/terraform/language/backend), [init](https://developer.hashicorp.com/terraform/cli/commands/init).

State bucket có thể chứa bootstrap state của chính nó sau migration; đây không còn vòng khởi tạo vì bucket đã tồn tại. Đổi lại phải giữ backend sống lâu hơn workload và có quy trình khôi phục. Không destroy ROOT A khi dọn lab.

### 6.4. State recovery và quyền

Nếu lock còn do tiến trình khác, xác minh tiến trình đó trước; không tắt locking để chạy tiếp. `force-unlock` chỉ xử lý đúng lock stale khi đã chắc không có writer, không phải lệnh sửa mọi lỗi backend. Nếu state bị mất/sai, dừng các writer, lưu evidence, đối chiếu version S3/lineage/serial và thực trạng; khôi phục dưới owner kiểm soát rồi review plan. Không đẩy ngẫu nhiên một backup cũ lên để làm plan “đẹp”.

Tránh cho mọi người đọc full remote state chỉ để lấy VPC ID. `terraform_remote_state` có thể cần quyền đọc snapshot; root outputs ít không đồng nghĩa underlying state không có secrets. Khi tách states sau này, cân nhắc truyền IDs qua contract/config store được phân quyền.

## Phần 7 — Terraform Deployment Walkthrough

Các lệnh dưới đây là **hướng dẫn cho một đợt thực hành sau khi review**, chưa được chạy trên AWS trong lần tạo tài liệu. Commands giả định terminal PowerShell ở gốc repository. Các expected outputs là hình dạng cần thấy, không phải log triển khai thật.

### 7.1. Bước 1 — Account, inventory và quyền

Mục tiêu: biết account/region/credit/expiry, tài nguyên đang có và ai được phép thay đổi. Files cần điền: tfvars/backend mẫu và bảng inventory/cost theo AWS constraints.

| Phạm vi | Quyền cần được cấp theo nhiệm vụ |
|---|---|
| Read/plan | Describe EC2/VPC/AMI/key pair, đọc state và dữ liệu liên quan |
| Network/compute apply | Tạo/sửa/xóa đúng VPC/subnet/routes/SG/EC2/EBS và tags cần thiết |
| Backend bootstrap | Bucket creation/versioning/encryption/public-access/policy theo bucket đã duyệt |
| Backend sử dụng | Đọc/ghi state và lock path; giới hạn bucket/prefix |
| Optional SSM | Tạo role/profile/attachment và PassRole giới hạn đúng role |

Đây là capability matrix, không phải một IAM policy đã thử trên account. Lân cần xây policy phù hợp resource ARN/conditions; không mặc định AdministratorAccess. Nếu có tài nguyên ngoài state, chọn reuse qua data/input hoặc import trước, không để Terraform tự nhận ownership theo tag.

Output mong đợi: inventory và quyền/chi phí được owner review. Lỗi thường gặp: thiếu quota/Free plan không cho feature, có EC2/VPC cũ chưa biết, credential sai account.

### 7.2. Bước 2 — Terraform và AWS CLI

Mục tiêu: toolchain đúng version/architecture. Cài từ [Terraform install](https://developer.hashicorp.com/terraform/install) và [AWS CLI install](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html); kiểm checksum/signature theo nguồn tải. `.terraform-version` không tự cài binary.

```powershell
terraform version
aws --version
```

Expected: Terraform 1.16.6 cho bộ ví dụ, CLI v2. Nếu version khác constraint, chọn toolchain phù hợp và review; không hạ constraint chỉ để giấu provider incompatibility.

### 7.3. Bước 3 — Credentials an toàn

Nếu account đã có IAM Identity Center/SSO phù hợp, cấu hình profile và đăng nhập:

```powershell
aws configure sso --profile nt548-lab
aws sso login --profile nt548-lab
$env:AWS_PROFILE = "nt548-lab"
aws sts get-caller-identity
```

SSO là phương án khi đã được account hỗ trợ; không yêu cầu tự bật một dịch vụ mới để theo bài. Nếu dùng cơ chế khác, nhận session/profile credentials tạm đã được cấp đúng quyền. Không dùng root access key, không điền key vào HCL/backend, không gửi token cho người khác. `AWS_PROFILE` ở đây chỉ có hiệu lực trong process/terminal đang dùng. [AWS CLI SSO](https://docs.aws.amazon.com/cli/latest/userguide/cli-configure-sso.html).

Expected: Account đúng 12 chữ số đã review, identity có quyền tương ứng. Lỗi expired token → đăng nhập lại; wrong account → dừng trước init/plan. Không in hoặc chụp credentials để debug.

### 7.4. Bước 4 — Tạo cấu trúc và điền dữ liệu

Chỉ khi bắt đầu implementation mới tạo cây `infra/` phần 3 và chép đúng code phần 5/6. Tạo bản làm việc từ `.example`; không bỏ qua việc thay placeholder:

```powershell
Copy-Item -LiteralPath infra/bootstrap/bootstrap.tfvars.example -Destination infra/bootstrap/bootstrap.tfvars
Copy-Item -LiteralPath infra/environments/shared/shared.tfvars.example -Destination infra/environments/shared/shared.tfvars
Copy-Item -LiteralPath infra/environments/shared/backend.hcl.example -Destination infra/environments/shared/backend.hcl
```

Điền account/region/AZ, IP quản trị `/32`, key pair có sẵn, instance types được Free plan/quota cho phép và disk sizing đã đo. Bucket name phải unique toàn S3 naming scope phù hợp. Private key tiếp tục nằm ngoài Terraform/state. Kiểm tra CIDR không trùng nhau và nằm trong VPC; sample CIDR không tự xác minh mạng hiện có.

### 7.5. Bước 5 — Provider/version và account guards

Files: `versions.tf`, `providers.tf`, `backend.hcl`. Đối chiếu version và hai `allowed_account_ids`; backend và provider cùng account trong bài. Owner kiểm tra bộ version dùng chung với teammate; khi nâng provider phải review plan và changelog, không chỉ đổi số.

Output mong đợi: không hardcode credentials; account/backend key/region khớp. Lỗi “unsupported argument” thường do copy schema khác provider version, không phải cần chuyển resource sang file khác.

### 7.6. Bước 6 — Review resources và module graph

Files: network/SG/IAM/main và hai modules. Kiểm tra root `source` relative đúng, chỉ ba node keys, module node nhận subnet/SG IDs. Không chạy Terraform ở `infra/` rồi kỳ vọng nó tự quét `environments/lab`.

Expected: graph tham chiếu rõ, không circular dependency, SG rules đúng source, IAM absent khi SSM tắt. Nếu module input thiếu, sửa contract/call site thay vì thêm default rỗng che lỗi.

### 7.7. Bước 7 — Inputs/outputs và AMI

Files: `variables.tf`, `locals.tf`, `data.tf`, `shared.tfvars`, `outputs.tf`. Kiểm tra instance type và Ubuntu amd64 đều x86_64, key pair/AMI cùng region, root foundation tag là shared. Đặt AMI ID đã kiểm tra nếu muốn tránh most_recent làm thay node ở đợt sau.

Expected: output map có ba key; không xuất secrets. “No matching AMI” → kiểm owner/filter/region/partition/permissions; “invalid key pair” → kiểm tên và region. Data EBS cùng AZ với instance, không phải disk tự gắn sang AZ khác.

### 7.8. Bước 8 — Bootstrap S3 và khóa state

ROOT A chưa có backend S3 ở lần đầu. Sau review plan của backend:

```powershell
terraform "-chdir=infra/bootstrap" init
terraform "-chdir=infra/bootstrap" fmt -check
terraform "-chdir=infra/bootstrap" validate
terraform "-chdir=infra/bootstrap" plan -var-file=bootstrap.tfvars -out=bootstrap.tfplan
terraform "-chdir=infra/bootstrap" show bootstrap.tfplan
```

Chỉ khi người thực hành đã kiểm tra plan mới thực hiện:

```powershell
terraform "-chdir=infra/bootstrap" apply bootstrap.tfplan
terraform "-chdir=infra/bootstrap" output state_bucket_name
```

Expected: bucket/versioning/encryption/block-public/TLS policy được quản lý; local state được bảo quản. Nếu name đã có chủ hoặc resource đã tồn tại ngoài state, đổi tên/đối soát ownership; không import object không thuộc nhóm. Điền bucket thật cho ROOT B; migration ROOT A theo phần 6.3 sau đó.

**Apply saved plan thực hiện ngay, không hỏi lại như apply tương tác.** Vì vậy bước review `show` và quyền áp dụng phải diễn ra trước lệnh này. Plan artifact cần được bảo vệ. [Apply command](https://developer.hashicorp.com/terraform/cli/commands/apply).

### 7.9. Bước 9 — fmt, init, validate, plan, apply foundation shared

```powershell
terraform "-chdir=infra" fmt -recursive
terraform "-chdir=infra/environments/shared" init -backend-config=backend.hcl
terraform "-chdir=infra/environments/shared" workspace show
terraform "-chdir=infra/environments/shared" validate
terraform "-chdir=infra/environments/shared" plan -var-file=shared.tfvars -out=shared.tfplan
terraform "-chdir=infra/environments/shared" show shared.tfplan
```

Review: đúng account/region, backend shared, workspace `default`, ba EC2, ba data EBS + ba root EBS, subnet/routing/SG đúng profile, IAM chỉ khi bật và không có replacement/deletion ngoài ý định. Review plan gắn với commit/input/lock file cụ thể; thay input/code sau plan thì tạo plan mới.

Sau review:

```powershell
terraform "-chdir=infra/environments/shared" apply shared.tfplan
```

Không thêm `-var-file` vào apply saved plan để nghĩ mình đổi input lúc apply. Saved plan đã chứa quyết định/values được lập trước. `terraform validate` xác nhận cấu hình và provider schema, không chứng minh IAM/quota/cost/API ở account sẽ thành công. Plan cũng chưa xác nhận capacity tại thời điểm apply. [Plan](https://developer.hashicorp.com/terraform/cli/commands/plan).

### 7.10. Bước 10 — Kiểm tra AWS sau provision

```powershell
terraform "-chdir=infra/environments/shared" output nodes
terraform "-chdir=infra/environments/shared" output subnet_ids
terraform "-chdir=infra/environments/shared" state list
aws ec2 describe-instances --filters "Name=tag:Project,Values=nt548-llmops" "Name=tag:Environment,Values=shared" --query "Reservations[].Instances[].{Id:InstanceId,State:State.Name,Subnet:SubnetId,PrivateIP:PrivateIpAddress,PublicIP:PublicIpAddress}" --region REPLACE_WITH_REGION
```

Expected: ba instance IDs trong Terraform khớp AWS; key `cp-1/worker-1/worker-2` đúng role, EBS cùng AZ/đã attach, routes và admin SG đúng. Tags dùng để tìm thêm tài nguyên, không thay đối soát IDs trong state. Kiểm tra Billing/IPv4/EBS thực tế; apply success chưa chứng minh Kubernetes đã chạy.

### 7.11. Bước 11 — Thay đổi có kiểm soát và drift

Bắt đầu bằng đổi tag/owner hợp lệ để đọc dấu `~`; sau đó xem một thay đổi AMI/instance type trong plan để hiểu update/replacement, không apply chỉ để thử nếu chưa backup/cost review. Đổi nội dung file không chắc tạo replacement; provider/resource attribute quyết định action.

```powershell
terraform "-chdir=infra/environments/shared" plan -var-file=shared.tfvars -detailed-exitcode
```

CLI exit code: 0 không thay đổi, 2 có thay đổi, 1 lỗi. Trong CI/PowerShell kiểm tra đúng ba trường hợp, không coi 2 là failure kỹ thuật. Drift từ Console cần được đánh giá: đổi code để giữ thay đổi được duyệt, hoặc plan đưa về desired state; `refresh-only` chỉ cập nhật state theo thực tế, không sửa cấu hình mong muốn. Tài nguyên ngoài state cần data/import phù hợp, không tự được phát hiện và quản lý hết. [Import](https://developer.hashicorp.com/terraform/language/import).

### 7.12. Bước 12 — Dọn foundation chung bằng destroy plan và kiểm kê

**Phạm vi ảnh hưởng:** teardown foundation dừng/xóa hạ tầng dùng chung của **cả dev, staging và production**. Đây không phải lệnh dọn riêng dev. Chỉ thực hiện theo lịch bảo trì đã thống nhất, backup/retention và review đúng tài nguyên; các lệnh dưới đây là hướng dẫn, chưa được chạy trong lần biên soạn.

Khi thực hành kết thúc và dữ liệu đã được kiểm tra/backup, lập teardown plan **chỉ cho ROOT B**:

```powershell
terraform "-chdir=infra/environments/shared" plan -destroy -var-file=shared.tfvars -out=teardown.tfplan
terraform "-chdir=infra/environments/shared" show teardown.tfplan
```

Sau khi review đúng tài nguyên lab và xác nhận dữ liệu được phép xóa:

```powershell
terraform "-chdir=infra/environments/shared" apply teardown.tfplan
terraform "-chdir=infra/environments/shared" state list
```

`terraform destroy -var-file=shared.tfvars` là lối tắt tương tác tương đương cho mục tiêu teardown; bài ưu tiên saved destroy plan để review. Lệnh sẽ xóa **cả data EBS đang được quản lý**; separate resource không đồng nghĩa tự giữ khi destroy. Dữ liệu thực cần retention/backup policy trước đó.

Expected: state ROOT B không còn managed resources, AWS không còn ba instances/volumes/network do root này quản lý. Kiểm tra thêm detached volumes, snapshots, EIPs, NAT, ALB, log retention và tài nguyên tạo ngoài Terraform. ROOT A/bucket versioned state được giữ; object versions vẫn có thể phát sinh phí. Không tự xóa backend hoặc tắt `prevent_destroy` để “dọn sạch” mà chưa có quy trình recovery/retention.

### 7.13. Bảng troubleshooting

| Triệu chứng | Kiểm tra | Hướng xử lý |
|---|---|---|
| `No valid credential sources` / expired token | Profile/session, shell đang dùng | Đăng nhập lại đúng profile; không hardcode keys |
| Account guard từ chối | STS Account và backend/provider guards | Dừng; chọn đúng account, không bỏ guard để chạy tiếp |
| Bucket không tồn tại/AccessDenied lúc init | Bootstrap, region/name, quyền state/lock | Sửa backend/role; không đổi key tùy tiện |
| Error acquiring state lock | Run khác hoặc lock stale | Xác minh writer; xử lý có owner, không mặc định `-lock=false` |
| Duplicate resource/module/variable | Copy cùng block vào nhiều file một module | Bỏ định nghĩa trùng; tách file không tạo namespace mới |
| Unknown argument | Provider version/schema/module contract | Đọc schema của version đã pin, kiểm spelling và root/child |
| AMI/key pair không khớp | Owner/region/architecture/AMI access | Pin ID được xác minh, không dùng AMI EKS cho cluster tự dựng |
| Unsupported instance/quota | Free plan, EC2 type/AZ/quota | Đổi thiết kế được duyệt; không tự nâng Paid plan |
| EC2 có public IP nhưng không kết nối | IGW/route association/SG/admin IP/key | Kiểm từng lớp; không mở `0.0.0.0/0` inbound để debug |
| Volume không attach/detach | AZ, attachment hiện có, filesystem đang dùng | Đối soát AWS và shutdown/unmount theo runbook khi có dữ liệu |
| Plan replace ngoài ý định | AMI most_recent, rename key/address hoặc changed immutable attribute | Dừng; pin AMI/moved block đúng hoặc chấp nhận thay thế sau review |
| `Plugin did not respond` / x509 lúc validate | CLI/provider process, local TLS/endpoint protection và log không chứa secrets | Phân biệt lỗi môi trường với lỗi HCL; thử môi trường được hỗ trợ, không tắt TLS verification mặc định |

## Phần 8 — Terraform Best Practices

### 8.1. Anti-pattern, hậu quả và cách khắc phục

| Anti-pattern | Vì sao xảy ra / hậu quả | Cách sửa phù hợp đồ án |
|---|---|---|
| Hardcode AWS credentials | Tiện copy, nhưng lộ trong source/log/plan/state | Credential chain/session tạm, role đúng nhiệm vụ |
| Commit state/secrets | Nhầm state là source; lộ data và gây state song song | Remote state có IAM/lock, ignore files và kiểm tracked paths |
| Một state quá lớn | Dồn mọi hệ thống/lifecycle vào một apply | Tách khi quyền/lifecycle/rủi ro khác; hiện giữ một foundation shared root, ba app env do GitOps quản lý |
| Quá nhiều states | Muốn mỗi resource “độc lập”; dependency và orchestration phức tạp | Group cùng capability/lifecycle, tránh state cho từng SG |
| Module cho mọi resource | Nhầm số module với chất lượng thiết kế | Chỉ tách khi có contract/reuse/policy rõ |
| Quá nhiều variables | Expose mọi argument; caller phải hiểu toàn AWS API | Giữ inputs có ý nghĩa; constants/derived values ở locals/module |
| Không pin CLI/provider/modules | Lần init sau dùng hành vi mới | Constraints + provider lock + module ref/version được review |
| `count` cho node danh tính ổn định | Xóa/reorder list đổi index | `for_each` với keys ổn định; refactor có mapping |
| `depends_on` ở mọi module | Plan conservative, unknown lan rộng | Dùng references; explicit dependency chỉ cho hidden behavior |
| Provisioner cài OS/Kubernetes | Retry/state/network làm apply khó đoán | Terraform chỉ AWS provisioning trong phạm vi bài; bàn giao outputs |
| Apply không review | Nhầm account, replacement/xóa disk | Saved plan đúng root/key/account, review trước apply |
| Console drift không quản lý | Code không còn phản ánh thiết kế | Ghi quyết định, code/import/refresh-only theo mục tiêu cụ thể |
| Thiếu naming/tags | Không biết owner/cost/lifecycle | Prefix + tags đồng nhất; IDs/state vẫn là bằng chứng ownership |
| Bỏ qua phí ẩn | Ba máy còn sáu disks/IP/traffic/backend versions | Inventory cost toàn bộ và giới hạn thời lượng |
| `ignore_changes` quá rộng | Plan xanh nhưng drift/policy bị che | Chỉ dùng khi ownership có chủ đích và có người nhận trách nhiệm |
| Destroy mà không kiểm tra app data | Terraform xóa volume theo code | Backup/retention/teardown plan, giữ backend riêng |

Không dùng `prevent_destroy` cho mọi resource rồi coi đó là production-ready. Nó chỉ là một lớp guard, có thể làm thao tác thay thế bị chặn và không ngăn Console/IAM-authorized deletion. Bảo vệ dữ liệu cần cả lifecycle, quyền và recovery đã thử.

### 8.2. Environment management và tránh nhầm production

| Cách | Cái được tách | Cái chưa tự tách | Khi dùng |
|---|---|---|---|
| Separate root directories | Composition, commands, backend config | IAM/account nếu vẫn dùng chung credentials | Khi hạ tầng có quyền/lifecycle khác; bài dùng foundation shared |
| Separate backend keys | State mappings và locking từng key | AWS account/quyền/operator | Mức tối thiểu cho các root độc lập |
| CLI workspaces | Nhiều state cho cùng config/backend | Credentials và policy isolation | Những bản môi trường tương tự có cùng phạm vi tin cậy |
| tfvars/`TF_VAR_*` | Input values | State/backend/môi trường bảo mật | Điều chỉnh cấu hình trong root đã chọn |

CLI workspaces không phù hợp để coi dev/prod đã cô lập khi cần credentials/access controls khác nhau. HCP Terraform workspaces là khái niệm sản phẩm khác; không suy hai loại giống nhau. [CLI workspaces](https://developer.hashicorp.com/terraform/cli/workspaces).

Khi mở rộng, dùng root/account/role/backend key phù hợp từng environment; CI mapping cố định repo path → credentials → backend. Trong đồ án hiện tại, foundation có local tag `shared`, provider/backend có account guard, lệnh chỉ rõ `-chdir`, key `nt548/shared/infrastructure.tfstate`, input file explicit và workspace `default`. Ba app env thuộc GitOps, không sinh thêm ba state cho cùng VPC/EC2. Những lớp này giảm nhầm lẫn nhưng không thay quyền IAM tối thiểu.

### 8.3. Nhịp vận hành theo nhóm

Issue ghi mục tiêu/cost/lifecycle → PR HCL/inputs không có secrets → fmt/validate → plan bằng identity đúng env → reviewer xem resource actions/account/key → apply đúng saved plan → verify AWS/state → ghi evidence và thông báo thay đổi bằng quy trình nhóm đã duyệt.

Đây là workflow đề xuất, chưa cài CI Terraform trong repo. Chưa cần thêm một platform/service mới chỉ để có thêm tool. Bài thực hành nên tạo bằng chứng: đổi file không đổi address; đổi tag được plan; AMI/key rename cần review; duplicate apply cùng state bị khóa đúng cách khi kiểm thử có kiểm soát.

## Phần 9 — Student MVP vs Production Evolution

### 9.1. Version A — MVP cho sinh viên

```text
infra/
  bootstrap/                 # root state bucket riêng
  environments/shared/          # root network + 3 EC2, SG/IAM trực tiếp
  modules/network/           # local module
  modules/ec2-node/          # local module
```

Một foundation dùng chung cho **ba app env thật**; hai modules; plan/apply có review; state S3 lock/versioning; input types/validation; version pin; node IDs/IPs làm handoff; có cost/teardown record. Không có HA control plane hoặc production claim. Đây là phiên bản nên học và triển khai trước sau khi network/cost được review.

### 9.2. Version B — Hướng production khi có nhu cầu thật

```text
infrastructure-live/
  accounts/
    dev/
      eu-example-1/
        network/              # root/state khi lifecycle cần tách
        compute/              # root/state, nhận network IDs qua contract
    prod/
      eu-example-1/
        network/
        compute/
  bootstrap/
  policies/

infrastructure-modules/       # chỉ tách repo khi có release/reuse độc lập
  network/
  compute-node/
  examples/
  tests/
  CHANGELOG.md
```

`eu-example-1` chỉ là nhãn minh họa, không phải AWS region để dùng. Có thể vẫn giữ monorepo với các directory này; tách repo modules không bắt buộc. Không provision cấu trúc B trong đồ án chỉ vì nó được trình bày ở đây.

| Dấu hiệu thực tế | Thay đổi nên xem xét | Giá phải trả |
|---|---|---|
| Hai môi trường có quyền khác nhau | Account/role/root/state tách rõ | Quản lý identity/promotion nhiều hơn |
| Network sống lâu, nhiều compute consumers | Tách network root/state và contract IDs | Orchestration, quyền output/state, thứ tự rollout |
| Nhiều dự án dùng cùng policy | Module release/version/changelog và compatibility tests | Release governance thay vì sửa local tức thời |
| Nhiều người thay đổi đồng thời | CI plan/apply có approval, concurrency theo state | Bảo quản plan artifacts và runner identity |
| Ràng buộc audit/compliance | Policy checks, traceability, retention/recovery drills | Thêm vận hành/chi phí/ownership |

Module version mới được thử ở dev, review plan rồi promote tới prod bằng thay đổi được theo dõi. Provider upgrade tương tự; không tự `init -upgrade` mọi env cùng lúc. Refactor phải xem address/state migration và rollback, không chỉ đổi cây thư mục.

### 9.3. Rubric production-readiness để tự đánh giá

- **Reproducibility:** toolchain/provider/module pin; AMI/inputs có version; người khác tạo được plan cùng phạm vi.
- **Isolation:** root/state/account/role rõ, secrets không trong Git, backend và provider guards được thử.
- **Change safety:** plan review, ownership rõ, replacement/destroy được nhận diện trước apply.
- **Recoverability:** state versioning và recovery procedure; app data backup riêng; không xóa backend cùng lab.
- **Cost control:** tính cả disk/IP/network/model, owner theo dõi và lịch kết thúc lab.
- **Maintainability:** module contract nhỏ, không excess wrappers/variables; README và evidence thực tế.

Có một cây thư mục giống production chưa đạt các tiêu chí này. Số liệu/claim chỉ ghi khi có kết quả chạy tương ứng; đồ án có thể trình bày rõ “lab implementation with production-oriented practices”.

## Phần 10 — Reference Materials và trạng thái kiểm tra

### 10.1. Nguồn chính thức để học tiếp

| Chủ đề | Tài liệu |
|---|---|
| Module/file/root semantics | [Files](https://developer.hashicorp.com/terraform/language/files), [module structure](https://developer.hashicorp.com/terraform/language/modules/develop/structure), [composition](https://developer.hashicorp.com/terraform/language/modules/develop/composition) |
| Inputs/locals/outputs/data | [Variables](https://developer.hashicorp.com/terraform/language/values/variables), [locals](https://developer.hashicorp.com/terraform/language/values/locals), [outputs](https://developer.hashicorp.com/terraform/language/values/outputs), [data sources](https://developer.hashicorp.com/terraform/language/data-sources) |
| Iteration/dependencies | [for_each](https://developer.hashicorp.com/terraform/language/meta-arguments/for_each), [count](https://developer.hashicorp.com/terraform/language/meta-arguments/count), [dynamic](https://developer.hashicorp.com/terraform/language/expressions/dynamic-blocks), [depends_on](https://developer.hashicorp.com/terraform/language/meta-arguments/depends_on) |
| State/backend/security | [State](https://developer.hashicorp.com/terraform/language/state/purpose), [S3 backend](https://developer.hashicorp.com/terraform/language/backend/s3), [locking](https://developer.hashicorp.com/terraform/language/state/locking), [sensitive data](https://developer.hashicorp.com/terraform/language/manage-sensitive-data) |
| Version/module evolution | [Provider requirements](https://developer.hashicorp.com/terraform/language/providers/requirements), [lock file](https://developer.hashicorp.com/terraform/language/files/dependency-lock), [module source](https://developer.hashicorp.com/terraform/language/modules/configuration), [refactoring](https://developer.hashicorp.com/terraform/language/modules/develop/refactoring) |
| CLI workflow | [Init](https://developer.hashicorp.com/terraform/cli/commands/init), [plan](https://developer.hashicorp.com/terraform/cli/commands/plan), [apply](https://developer.hashicorp.com/terraform/cli/commands/apply), [import](https://developer.hashicorp.com/terraform/language/import), [workspaces](https://developer.hashicorp.com/terraform/cli/workspaces) |
| AWS provider schema/source | [AWS Provider](https://registry.terraform.io/providers/hashicorp/aws/6.69.1/docs), [provider source tag](https://github.com/hashicorp/terraform-provider-aws/tree/v6.69.1) |
| Ubuntu AMI và AWS access | [Canonical AMIs](https://ubuntu.com/aws/docs/aws-how-to/instances/find-ubuntu-images/), [AWS CLI SSO](https://docs.aws.amazon.com/cli/latest/userguide/cli-configure-sso.html), [IMDS](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/configuring-instance-metadata-service.html) |
| Billing/account | [Free account plans](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html), [EC2 pricing](https://aws.amazon.com/ec2/pricing/on-demand/), [EBS pricing](https://aws.amazon.com/ebs/pricing/), [VPC pricing](https://aws.amazon.com/vpc/pricing/) |

Repository nên đọc như **mẫu để phân tích**, không sao chép nguyên bộ vào đồ án:

- [hashicorp/terraform-provider-aws](https://github.com/hashicorp/terraform-provider-aws): nguồn provider và resource docs/tests, hữu ích để đối chiếu arguments theo tag đã pin.
- [hashicorp/learn-terraform-modules](https://github.com/hashicorp/learn-terraform-modules): ví dụ học modules của HashiCorp, đọc semantics và cấu trúc.
- [terraform-aws-modules/terraform-aws-vpc](https://github.com/terraform-aws-modules/terraform-aws-vpc): module cộng đồng; xem inputs/outputs/examples và bề mặt cấu hình. Không phải module chính thức của AWS/HashiCorp chỉ vì dùng AWS.
- [terraform-aws-modules/terraform-aws-ec2-instance](https://github.com/terraform-aws-modules/terraform-aws-ec2-instance): so sánh contract của module reuse rộng với module nhỏ của bài.

Mức phù hợp của repository/module cần đánh giá theo maintenance, compatibility, license, security và nhu cầu thật ở thời điểm sử dụng.

### 10.2. Trạng thái kiểm tra ví dụ trong lần biên soạn

Các dòng tải binary/Windows phản ánh lượt biên soạn ban đầu cùng ngày. Sau khi đổi root thành `shared`, đã chạy lại format check và init/validate trên WSL cho đúng 27 file trích từ bản hiện tại; không chạy lại Windows validate hoặc AWS plan/apply.

| Kiểm tra thực chạy | Kết quả |
|---|---|
| Terraform 1.16.6 Windows/Linux binaries | Tải từ HashiCorp, đối chiếu SHA256SUMS; dùng bản tạm phục vụ kiểm tra |
| Implementation trong tài liệu | 27 file mẫu: 24 `.tf` và 3 file cấu hình `.example`; có hai child modules |
| `terraform fmt -recursive` và format check | Đạt cho bộ `.tf` mẫu |
| Windows `init -backend=false` | Tải provider 6.69.1 có chữ ký HashiCorp thành công |
| Windows `validate` | Bị chặn ở local plugin TLS handshake (`x509: certificate signed by unknown authority`), chưa tới chẩn đoán HCL |
| Ubuntu/WSL, Terraform 1.16.6 Linux amd64 + AWS Provider 6.69.1 | Cả ROOT A/bootstrap và ROOT B/shared: `init -backend=false`, `validate -json` exit 0; mỗi root 0 errors, 0 warnings |
| AWS backend init, plan, apply, destroy, lock concurrency hoặc migration thật | Không chạy; không sử dụng AWS credentials hoặc tạo tài nguyên |

Code được kiểm tra trong thư mục tạm; các file Terraform thực chưa được đặt vào repo. Không tắt TLS verification để vượt lỗi Windows. `validate` trên WSL là kiểm tra cú pháp/schema/type/reference, không phải AWS integration test. Các placeholder và profile network vẫn cần review trước triển khai. Bản trước dùng root `lab` được ghi tại [báo cáo xác minh ban đầu](../archive/README.md#docs-history); bộ `shared` hiện tại được kiểm tra riêng và ghi ở [audit ba môi trường](../archive/README.md#docs-history).

Kể cả khi fmt/validate đạt, các dữ liệu người dùng phải điền và quyền/quota/AMI/account vẫn phải kiểm tra ở một đợt plan có chủ đích sau review. Không có benchmark chi phí, kết quả apply hoặc bằng chứng “đã dựng ba EC2” trong tài liệu này.

### 10.3. Tự kiểm tra đã hiểu hay chưa

1. Nếu đổi `main.tf` thành `compute.tf` cùng root, resource address có đổi không? Vì sao?
2. Vì sao hai child modules vẫn có thể nằm cùng một state?
3. Điều gì xảy ra nếu `worker-1` đổi thành `worker-a` mà không có mapping?
4. Vì sao tfvars khác nhau chưa đủ để tách dev/prod?
5. Backend dùng credentials và khởi tạo ở thời điểm nào so với provider resources?
6. Vì sao separate data EBS vẫn bị xóa khi destroy lab root?
7. Nếu AMI most_recent đổi, plan có thể đề xuất điều gì?
8. Ba EC2 có public IP thì source `/32`, routing, key pair và IAM khác nhau ở đâu?
9. State backup bảo vệ được phần nào, và không bảo vệ dữ liệu nào?
10. Khi nào hai module hiện tại nên được tách thêm, và bằng chứng nhu cầu là gì?

[Về mục lục hạ tầng](../engineering/infrastucture/README.md).
