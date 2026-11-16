"""Tải công cụ/chart đã pin và render ESO local; không gọi Kubernetes/AWS API."""

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import platform
import ssl
import subprocess
import sys
import tarfile
import tempfile
from urllib.request import urlopen

import yaml


ROOT = Path(__file__).resolve().parents[4]
SOURCE = ROOT / "gitops/platform/external-secrets"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def cache_file(url, expected, destination, context):
    require(url.startswith("https://"), "Chỉ tải qua HTTPS.")
    require(not destination.is_symlink(), "Cache file không được là symlink.")
    if destination.exists():
        require(destination.is_file() and digest(destination) == expected, "Checksum cache không khớp; không ghi đè file cũ.")
        return destination
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as handle:
            temporary = Path(handle.name)
            with urlopen(url, context=context, timeout=60) as response:
                total = 0
                while chunk := response.read(1024 * 1024):
                    total += len(chunk)
                    require(total <= 128 * 1024 * 1024, "Archive tải về lớn bất thường.")
                    handle.write(chunk)
        require(digest(temporary) == expected, "Checksum tải về không khớp pin trong Git.")
        os.replace(temporary, destination)
        return destination
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def inspect_documents(documents, contract):
    namespace, watched = contract["namespace"], contract["watchedNamespace"]
    release = contract["releaseName"]
    require((namespace, watched, release) == ("external-secrets", "rag-dev", "nt548-eso-dev"), "Preview chỉ hỗ trợ contract ESO dev đã chọn.")
    seen, deployments = set(), []
    for obj in documents:
        kind, meta = obj["kind"], obj["metadata"]
        key = (obj["apiVersion"], kind, meta.get("namespace", ""), meta["name"])
        require(key not in seen, "Hai nguồn cùng tạo một object; dừng để đối soát owner.")
        seen.add(key)
        if meta.get("namespace"):
            require(meta["namespace"] in (namespace, watched), "Object xuất hiện ngoài hai namespace được chọn.")
        if kind in ("Role", "ClusterRole"):
            if kind == "ClusterRole":
                require(meta["name"] == release + "-cert-metadata", "Không nhận ClusterRole mặc định ngoài metadata cert.")
            else:
                require(meta.get("namespace") in (namespace, watched), "Role phải có namespace rõ ràng.")
            for rule in obj.get("rules", []):
                require("*" not in rule.get("verbs", []) and "*" not in rule.get("resources", []), "RBAC wildcard ngoài contract.")
                require(not ("serviceaccounts/token" in rule.get("resources", []) and "create" in rule.get("verbs", [])), "TokenRequest phải được cấp riêng ở bước binding AWS.")
                if kind == "ClusterRole":
                    require(set(rule.get("apiGroups", [])) <= {"apiextensions.k8s.io", "admissionregistration.k8s.io"}, "ClusterRole không được đọc Secrets hoặc dữ liệu ứng dụng.")
                    require(set(rule.get("resources", [])) <= {"customresourcedefinitions", "validatingwebhookconfigurations"}, "ClusterRole chỉ quản lý metadata CRD/webhook.")
                    if set(rule["verbs"]) & {"update", "patch", "delete", "create"}:
                        require(set(rule["verbs"]) <= {"update", "patch"} and bool(rule.get("resourceNames")), "Ghi metadata cluster phải giới hạn theo tên.")
                        allowed = {"customresourcedefinitions": {"externalsecrets.external-secrets.io", "secretstores.external-secrets.io"}, "validatingwebhookconfigurations": {"externalsecret-validate", "secretstore-validate"}}
                        for resource in rule["resources"]:
                            require(set(rule["resourceNames"]) <= allowed[resource], "Cert controller không được ghi metadata ngoài ESO.")
                if "secrets" in rule.get("resources", []) and meta.get("namespace") == namespace:
                    require(rule.get("resourceNames") == [release + "-webhook"] and set(rule["verbs"]) <= {"get", "update", "patch"}, "Cert controller chỉ được đọc/sửa Secret TLS của nó.")
        if kind == "ClusterRoleBinding":
            require(obj["roleRef"] == {"apiGroup": "rbac.authorization.k8s.io", "kind": "ClusterRole", "name": release + "-cert-metadata"}, "Không bind role cấp cluster khác.")
            require(obj["subjects"] == [{"kind": "ServiceAccount", "name": release + "-cert-controller", "namespace": namespace}], "Binding metadata chỉ dành cho cert controller.")
        if kind == "RoleBinding":
            expected_name, account, target = (release + "-controller", release, watched) if meta["name"] == release + "-controller" else (release + "-cert-local", release + "-cert-controller", namespace)
            require(meta["name"] == expected_name and meta.get("namespace") == target, "RoleBinding ngoài phạm vi đã chọn.")
            require(obj["roleRef"] == {"apiGroup": "rbac.authorization.k8s.io", "kind": "Role", "name": expected_name}, "Không bind ClusterRole hoặc role khác qua namespace.")
            require(obj["subjects"] == [{"kind": "ServiceAccount", "name": account, "namespace": namespace}], "RoleBinding trỏ sai tài khoản ESO.")
        if kind == "Secret":
            require(meta["name"] == release + "-webhook" and meta.get("namespace") == namespace, "Chart không được tạo provider Secret.")
        if kind == "CustomResourceDefinition":
            require(obj["spec"]["scope"] == "Namespaced", "Không bật CRD chức năng cluster ở bước dev.")
        if kind == "Deployment":
            require(meta.get("namespace") == namespace and obj["spec"]["replicas"] == 1, "Deployment phải nằm ở namespace ESO với một replica.")
            containers = obj["spec"]["template"]["spec"]["containers"]
            require(len(containers) == 1, "Không nhận sidecar ngoài contract.")
            container = containers[0]
            require(container["image"] == "ghcr.io/external-secrets/external-secrets:v2.15.0", "Image phải khớp phiên bản ESO đã pin.")
            require(bool(container.get("resources", {}).get("requests")) and bool(container["resources"].get("limits")), "Thiếu requests/limits.")
            security = container["securityContext"]
            require(security.get("runAsNonRoot") is True and security.get("allowPrivilegeEscalation") is False and security.get("readOnlyRootFilesystem") is True, "Không hạ securityContext mặc định.")
            if meta["name"] == release:
                require("--namespace=rag-dev" in container["args"], "Controller chính chưa scope rag-dev.")
            deployments.append(meta["name"])
    require(set(deployments) == {release, release + "-webhook", release + "-cert-controller"}, "Thiếu một trong ba Deployment của chart.")
    require(("rbac.authorization.k8s.io/v1", "Role", watched, release + "-controller") in seen, "Thiếu Role của controller chính tại rag-dev.")
    require(("rbac.authorization.k8s.io/v1", "Role", namespace, release + "-cert-local") in seen, "Thiếu Role TLS riêng; không dùng riêng values.yaml để cài.")
    for kind, object_namespace, name in (("RoleBinding", watched, release + "-controller"), ("RoleBinding", namespace, release + "-cert-local"), ("ClusterRole", "", release + "-cert-metadata"), ("ClusterRoleBinding", "", release + "-cert-metadata")):
        require(("rbac.authorization.k8s.io/v1", kind, object_namespace, name) in seen, "Thiếu RBAC đi kèm chart và values.")
    return {"object_count": len(documents), "kinds": dict(Counter(x["kind"] for x in documents)), "deployments": sorted(deployments), "main_secret_namespace": watched, "cluster_secret_permissions": False}


def inspect_bindings(documents):
    require(len(documents) == 5 and all(x["metadata"].get("namespace") == "rag-dev" for x in documents), "Binding dev chỉ có năm objects trong rag-dev.")
    objects = {(x["kind"], x["metadata"]["name"]): x for x in documents}
    expected = {("ServiceAccount", "eso-aws-reader"), ("Role", "eso-token-request"), ("RoleBinding", "eso-token-request"), ("SecretStore", "rag-aws-secrets-manager"), ("ExternalSecret", "rag-provider-credentials")}
    require(set(objects) == expected, "Sai danh mục binding hoặc có Secret chứa giá trị trong nguồn.")
    sa = objects[("ServiceAccount", "eso-aws-reader")]
    require(sa.get("automountServiceAccountToken") is False and sa["metadata"]["annotations"].get("eks.amazonaws.com/role-arn") == "arn:aws:iam::682849160611:role/nt548-g5-eso-rag-dev-reader", "Danh tính AWS không đúng role dev.")
    require(objects[("Role", "eso-token-request")]["rules"] == [{"apiGroups": [""], "resources": ["serviceaccounts/token"], "resourceNames": ["eso-aws-reader"], "verbs": ["create"]}], "TokenRequest phải chỉ đúng ServiceAccount reader.")
    binding = objects[("RoleBinding", "eso-token-request")]
    require(binding["roleRef"] == {"apiGroup": "rbac.authorization.k8s.io", "kind": "Role", "name": "eso-token-request"} and binding["subjects"] == [{"kind": "ServiceAccount", "name": "nt548-eso-dev", "namespace": "external-secrets"}], "RoleBinding TokenRequest sai chủ thể hoặc role.")
    store = objects[("SecretStore", "rag-aws-secrets-manager")]
    require(store["apiVersion"] == "external-secrets.io/v1" and store["spec"]["provider"] == {"aws": {"service": "SecretsManager", "region": "ap-southeast-1", "auth": {"jwt": {"serviceAccountRef": {"name": "eso-aws-reader", "audiences": ["sts.amazonaws.com"]}}}}}, "SecretStore phải dùng JWT đúng audience; không dùng access key/fallback identity.")
    external = objects[("ExternalSecret", "rag-provider-credentials")]
    expected_spec = {"refreshInterval": "5m", "secretStoreRef": {"name": "rag-aws-secrets-manager", "kind": "SecretStore"}, "target": {"name": "rag-provider-credentials", "creationPolicy": "Owner", "deletionPolicy": "Retain"}, "data": [{"secretKey": "AWS_BEARER_TOKEN_BEDROCK", "remoteRef": {"key": "nt548/rag/dev/provider", "property": "AWS_BEARER_TOKEN_BEDROCK"}}]}
    require(external["apiVersion"] == "external-secrets.io/v1" and external["spec"] == expected_spec, "ExternalSecret phải chỉ đúng một trường dev; không dataFrom/template chứa giá trị.")
    require(external["metadata"]["annotations"].get("argocd.argoproj.io/sync-options") == "Prune=false,Delete=false", "Chưa bảo vệ vòng đời ExternalSecret Owner.")
    return {"dev_binding_objects": len(documents), "token_request_account": "rag-dev/eso-aws-reader", "provider_values_in_git": False}


def inspect_gitops(chart_documents, contract, binding_documents, bootstrap):
    git = "git@github.com:23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep.git"
    for stem, namespace in (("external-secrets", "external-secrets"), ("rag-dev-secrets", "rag-dev")):
        app, project = bootstrap[stem + "-application"], bootstrap[stem + "-project"]
        require(app["spec"]["project"] == project["metadata"]["name"], "Application trỏ sai Project.")
        require(app["metadata"]["namespace"] == project["metadata"]["namespace"] == "argocd" and "finalizers" not in app["metadata"], "Sai namespace hoặc có cascade finalizer.")
        require("automated" not in app["spec"].get("syncPolicy", {}), "Không auto-sync trước review.")
        require(app["spec"]["destination"] == {"server": "https://kubernetes.default.svc", "namespace": namespace}, "Destination ngoài contract.")
        expected_namespaces = {"external-secrets", "rag-dev"} if stem == "external-secrets" else {"rag-dev"}
        require({(x["server"], x["namespace"]) for x in project["spec"]["destinations"]} == {("https://kubernetes.default.svc", ns) for ns in expected_namespaces}, "Project destination không được mở sang môi trường khác.")
        documents = chart_documents if stem == "external-secrets" else binding_documents
        cluster, namespaced = set(), set()
        for obj in documents:
            group = obj["apiVersion"].split("/")[0] if "/" in obj["apiVersion"] else ""
            meta = obj["metadata"]
            if obj["kind"] in ("CustomResourceDefinition", "ClusterRole", "ClusterRoleBinding", "ValidatingWebhookConfiguration"):
                cluster.add((group, obj["kind"], meta["name"]))
            else:
                namespaced.add((group, obj["kind"]))
                require({"server": "https://kubernetes.default.svc", "namespace": meta["namespace"]} in project["spec"]["destinations"], "Project không bao đúng namespace render.")
        require({(x["group"], x["kind"], x["name"]) for x in project["spec"]["clusterResourceWhitelist"]} == cluster, "Cluster allowlist không khớp resource đã render.")
        require({(x["group"], x["kind"]) for x in project["spec"]["namespaceResourceWhitelist"]} == namespaced, "Namespace kinds allowlist quá rộng/thiếu.")
        require(all(set(x) == {"group", "kind"} for x in project["spec"]["namespaceResourceWhitelist"]), "CRD live không hỗ trợ whitelist namespace theo tên.")
    app = bootstrap["external-secrets-application"]["spec"]
    require("source" not in app and "sources" not in bootstrap["rag-dev-secrets-application"]["spec"], "Không khai báo source và sources gây nguồn có thể bị bỏ qua.")
    sources = app["sources"]
    require(len(sources) == 3 and sources[0] == {"repoURL": "https://charts.external-secrets.io", "chart": "external-secrets", "targetRevision": contract["chart"]["version"], "helm": {"version": "v3", "releaseName": contract["releaseName"], "valueFiles": ["$values/gitops/platform/external-secrets/values.yaml"]}}, "Chart Application không khớp pin/values.")
    require(sources[1] == {"repoURL": git, "targetRevision": "main", "path": "gitops/platform/external-secrets/rbac"} and sources[2] == {"repoURL": git, "targetRevision": "main", "ref": "values"}, "Thiếu nguồn RBAC hoặc values Git.")
    ignores = app["ignoreDifferences"]
    expected_ignores = [{"group": "", "kind": "Secret", "namespace": "external-secrets", "name": "nt548-eso-dev-webhook", "jsonPointers": ["/data"]}, *[{"group": "admissionregistration.k8s.io", "kind": "ValidatingWebhookConfiguration", "name": name, "jqPathExpressions": [".webhooks[]?.clientConfig.caBundle"]} for name in ("externalsecret-validate", "secretstore-validate")]]
    require(ignores == expected_ignores and set(app["syncPolicy"]["syncOptions"]) == {"ServerSideApply=true", "RespectIgnoreDifferences=true", "FailOnSharedResource=true"}, "Chỉ ignore data TLS/CA được controller quản lý; giữ SSA/shared-resource guard.")
    require(bootstrap["rag-dev-secrets-application"]["spec"]["source"] == {"repoURL": git, "targetRevision": "main", "path": "gitops/platform/environments/dev"}, "Sai nguồn cấu hình dev.")
    require(set(bootstrap["external-secrets-project"]["spec"]["sourceRepos"]) == {git, "https://charts.external-secrets.io"} and bootstrap["rag-dev-secrets-project"]["spec"]["sourceRepos"] == [git], "Không mở rộng source repo.")
    return {"argo_applications": 2, "gitops_bootstrap_verified_locally": True}


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact-dir", type=Path, default=Path.home() / ".local/share/nt548/eso-chart-preview")
    parser.add_argument("--ca-bundle", type=Path)
    args = parser.parse_args()
    require(platform.system() == "Linux" and platform.machine() in ("x86_64", "amd64"), "Chạy bằng Python của Ansible venv trong Ubuntu WSL amd64.")
    path = args.artifact_dir
    require(path.is_absolute() and not path.is_symlink(), "Artifact phải là đường tuyệt đối, không symlink.")
    path = path.resolve()
    require(path.is_relative_to(Path.home()) and not path.is_relative_to(ROOT), "Artifact phải ở Linux home ngoài Git.")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    contract = json.loads((SOURCE / "chart-source.json").read_text())
    context = ssl.create_default_context(cafile=str(args.ca_bundle) if args.ca_bundle else None)
    helm_archive = cache_file(contract["helm"]["url"], contract["helm"]["sha256"], path / "helm.tar.gz", context)
    chart = cache_file(contract["chart"]["url"], contract["chart"]["sha256"], path / "external-secrets.tgz", context)
    binary = path / "helm"
    require(not binary.is_symlink(), "Helm binary không được là symlink.")
    with tarfile.open(helm_archive) as archive:
        member = archive.getmember("linux-amd64/helm")
        require(member.isfile() and member.size < 100 * 1024 * 1024, "Helm archive không đúng binary đã chọn.")
        binary_data = archive.extractfile(member).read()
    if binary.exists():
        require(digest(binary) == hashlib.sha256(binary_data).hexdigest(), "Helm binary cache đã đổi.")
    else:
        binary.write_bytes(binary_data)
    binary.chmod(0o700)
    env = os.environ.copy()
    env.update({"KUBECONFIG": "/dev/null", "HELM_CONFIG_HOME": str(path / "config"), "HELM_CACHE_HOME": str(path / "cache"), "HELM_DATA_HOME": str(path / "data"), "HELM_PLUGINS": str(path / "plugins")})

    def helm(*arguments):
        result = subprocess.run([str(binary), *arguments], env=env, capture_output=True, text=True, timeout=120)
        require(result.returncode == 0, "Helm render/lint thất bại: " + result.stderr[:2000])
        return result.stdout

    require(helm("version", "--short").startswith("v" + contract["helm"]["version"] + "+"), "Version Helm không khớp pin.")
    metadata = yaml.safe_load(helm("show", "chart", str(chart)))
    require(metadata["name"] == contract["chart"]["name"] and metadata["version"] == contract["chart"]["version"], "Metadata chart không khớp pin.")
    values = SOURCE / "values.yaml"
    lint = helm("lint", str(chart), "--strict", "--values", str(values))
    rendered = helm("template", contract["releaseName"], str(chart), "--namespace", contract["namespace"], "--kube-version", contract["kubernetesVersion"], "--include-crds", "--values", str(values))
    kustomization = yaml.safe_load((SOURCE / "rbac/kustomization.yaml").read_text())
    require(set(kustomization) == {"apiVersion", "kind", "resources"} and kustomization["resources"] == ["cert-controller.yaml"], "RBAC Kustomize có transform mới; cần bổ sung renderer trước khi kiểm.")
    rbac = (SOURCE / "rbac/cert-controller.yaml").read_text()
    documents = [x for x in yaml.safe_load_all(rendered + "\n---\n" + rbac) if x]
    binding_folder = ROOT / "gitops/platform/environments/dev"
    resources = yaml.safe_load((binding_folder / "kustomization.yaml").read_text())
    require(set(resources) == {"apiVersion", "kind", "resources"} and resources["resources"] == ["eso-aws-reader.yaml", "eso-token-request-rbac.yaml", "rag-secret-store.yaml", "rag-provider-external-secret.yaml"], "Cấu hình dev có nguồn hoặc transform ngoài hợp đồng.")
    bindings = [obj for name in resources["resources"] for obj in yaml.safe_load_all((binding_folder / name).read_text()) if obj]
    bootstrap = {stem + "-" + kind: yaml.safe_load((ROOT / "gitops/bootstrap" / (stem + "-" + kind + ".yaml")).read_text()) for stem in ("external-secrets", "rag-dev-secrets") for kind in ("application", "project")}
    report = {"status": "LOCAL_PREVIEW_PASS", "chart_version": metadata["version"], "kubernetes_version_for_render": contract["kubernetesVersion"], **inspect_documents(documents, contract), **inspect_bindings(bindings), **inspect_gitops(documents, contract, bindings, bootstrap), "cluster_changed": False, "aws_calls": False, "runtime_verified": False}
    for filename, content in (("helm-lint.txt", lint), ("rendered-helm.yaml", rendered), ("rendered-combined.yaml", rendered + "\n---\n" + rbac), ("summary.json", json.dumps(report, indent=2) + "\n")):
        destination = path / filename
        require(not destination.is_symlink(), "File artifact không được là symlink.")
        destination.write_text(content)
        destination.chmod(0o600)
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError, yaml.YAMLError, subprocess.SubprocessError, tarfile.TarError) as error:
        print(json.dumps({"status": "ERROR", "message": str(error)}, ensure_ascii=False))
        sys.exit(1)
