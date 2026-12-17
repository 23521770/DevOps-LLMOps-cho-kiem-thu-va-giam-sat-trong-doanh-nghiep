// Job dùng "Pipeline script from SCM" để cung cấp biến scm.
// Kiểm source/build/scan; publish ECR tùy chọn sau Plan và duyệt riêng, không deploy.
pipeline {
  agent { label 'ci-linux' }

  options {
    // Gồm RAG CPU build tùy chọn, frontend và publication; từng stage có giới hạn riêng.
    timeout(time: 120, unit: 'MINUTES')
    disableConcurrentBuilds()
    disableRestartFromStage()
    skipDefaultCheckout()
  }

  triggers {
    githubPush()
  }

  parameters {
    booleanParam(name: 'BUILD_RAG_IMAGE', defaultValue: false,
      description: 'Build/quét RAG CPU trên agent; chưa push, restore KB hoặc gọi model.')
    booleanParam(name: 'PUBLISH_FRONTEND', defaultValue: false,
      description: 'Chuẩn bị Plan ECR sau test/scan; vẫn phải duyệt Plan trong Jenkins trước khi push.')
    booleanParam(name: 'PUBLISH_RAG_IMAGE', defaultValue: false,
      description: 'Chỉ publish RAG sau build/scan cùng lượt và duyệt Plan riêng; không deploy hoặc gọi model.')
  }

  stages {
    stage('Checkout') {
      steps {
        // Lấy đúng commit và credential đọc repo do job Jenkins khai báo.
        script {
          def source = checkout scm
          env.CI_SOURCE_COMMIT = source.GIT_COMMIT
          env.CI_SOURCE_BRANCH = source.GIT_BRANCH
          env.CI_SOURCE_URL = source.GIT_URL
        }
        sh 'git rev-parse HEAD'
      }
    }

    stage('Validate publication selection') {
      when { expression { params.PUBLISH_RAG_IMAGE } }
      steps {
        script {
          if (!params.BUILD_RAG_IMAGE) {
            error('PUBLISH_RAG_IMAGE cần BUILD_RAG_IMAGE=true trong cùng lượt chạy.')
          }
          if (env.JOB_NAME != 'ci-root-tests' || env.CHANGE_ID || env.TAG_NAME ||
              (env.BRANCH_NAME && env.BRANCH_NAME != 'main') ||
              !(env.CI_SOURCE_BRANCH in ['main', 'origin/main']) ||
              !(env.CI_SOURCE_URL in [
                'https://github.com/23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep.git',
                'git@github.com:23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep.git'
              ])) {
            error('Chỉ cho phép publish từ ci-root-tests trên main đáng tin cậy.')
          }
        }
      }
    }

    stage('Secret scan') {
      steps {
        // Chỉ đọc source HEAD; thiếu scanner hoặc scan lỗi phải chặn job.
        sh 'python3 scripts/quality/scan-secrets.py'
      }
    }

    stage('Root Python tests') {
      steps {
        sh '''
          python3 -m venv .venv
          .venv/bin/python -m pip install --disable-pip-version-check -e '.[dev]'
          .venv/bin/python -m pytest -q
          # Fixture runner build/publish không dùng AWS hoặc model thật.
          .venv/bin/python -m unittest discover -s ci/tests -p 'test_*frontend*.py' -q
          .venv/bin/python -m unittest discover -s ci/tests -p 'test_*rag*.py' -q
        '''
      }
    }

    stage('RAG prototype tests') {
      steps {
        // Chỉ cài dependency của các test mock. Không tải Torch/BKAI hoặc gọi model thật.
        sh '''
          .venv/bin/python -m pip install --disable-pip-version-check -r ci/requirements-prototype-tests.txt
          # Cho cả test con gọi python -m tìm thấy package RAG trong source checkout.
          PYTHONPATH="$PWD/llmops-model-eval-db-design" .venv/bin/python -m pytest -q llmops-model-eval-db-design/rag_prototype/tests
        '''
      }
    }

    stage('RAG quality gate replay') {
      steps {
        // PASS/FAIL/ERROR trên report lịch sử của Phú; không coi là chất lượng image mới.
        sh 'python3 ci/check-rag-quality.py --action replay --output ".ci-rag-review/build-${BUILD_NUMBER}-quality.json"'
      }
    }

    stage('Cleanup stale CI artifacts') {
      when { expression { params.BUILD_RAG_IMAGE } }
      options { timeout(time: 3, unit: 'MINUTES') }
      steps {
        // Dọn riêng review artifact cũ trước build RAG; không chạm workspace/Jenkins home.
        sh '''
          set -eu
          plan=".ci-rag-review/build-${BUILD_NUMBER}-cleanup.json"
          python3 ci/cleanup-ci-artifacts.py --action plan --min-age-minutes 10 --plan-file "$PWD/$plan"
          python3 ci/cleanup-ci-artifacts.py --action apply --plan-file "$PWD/$plan"
          python3 ci/cleanup-ci-artifacts.py --action verify --plan-file "$PWD/$plan"
        '''
      }
    }

    stage('RAG image build and scan') {
      when { expression { params.BUILD_RAG_IMAGE } }
      options { timeout(time: 45, unit: 'MINUTES') }
      steps {
        // Không cần Docker daemon hoặc model credential; build đúng Git objects.
        script {
          def result = sh(returnStdout: true, script: '''
            python3 ci/build-scan-rag.py --action run \
              --repo "$PWD" --expected-commit "$CI_SOURCE_COMMIT" \
              --buildctl /opt/jenkins/tools/buildkit-0.35.0/bin/buildctl \
              --trivy /opt/jenkins/tools/trivy-0.76.2/trivy \
              --summary-output ".ci-rag-review/build-${BUILD_NUMBER}-image.json"
          ''').trim()
          echo result
          env.CI_RAG_BUILD_RESULT = result
        }
      }
    }

    stage('Frontend checks') {
      steps {
        // Cài đúng package-lock rồi kiểm cả source và dependency phát triển.
        // Stage này kiểm source, image được build ở stage riêng bên dưới.
        dir('frontend') {
          sh '''
            node --version
            npm --version
            npm ci --no-audit --no-fund
            npm run lint
            npm test -- --run
            npm run typecheck
            npm run build
            npm audit --audit-level=high
          '''
        }
      }
    }

    stage('Frontend image build and scan') {
      options {
        // Runner giới hạn build 20 phút và scan 11 phút; thêm thời gian dọn.
        timeout(time: 35, unit: 'MINUTES')
      }
      steps {
        // Chỉ tạo archive/reports trên agent; runner trả khác 0 khi scan FAIL/ERROR.
        script {
          def result = sh(returnStdout: true, script: '''
          set -eu
          commit="$(git rev-parse --verify 'HEAD^{commit}')"
          python3 ci/build-scan-frontend.py \
            --action run \
            --repo "$PWD" \
            --expected-commit "$commit" \
            --buildctl /opt/jenkins/tools/buildkit-0.35.0/bin/buildctl \
            --trivy /opt/jenkins/tools/trivy-0.76.2/trivy
          ''').trim()
          echo result
          env.CI_FRONTEND_BUILD_RESULT = result
        }
      }
    }

    stage('Frontend publication plan') {
      when { expression { params.PUBLISH_FRONTEND } }
      options { timeout(time: 5, unit: 'MINUTES') }
      steps {
        script {
          // Checkout dùng credential SCM hiện có; guard chặn main đổi trước Plan.
          def fresh = checkout scm
          if (fresh.GIT_COMMIT != env.CI_SOURCE_COMMIT) {
            error('Main đã đổi sau build; dừng trước publish và chạy build mới.')
          }
          def planned = sh(returnStdout: true,
            script: 'python3 ci/jenkins-frontend-publish.py --action plan --output review').trim()
          def boundary = planned.indexOf('\n')
          if (boundary < 0 || !(planned.substring(0, boundary) ==~ /[a-f0-9]{64}/)) {
            error('Không nhận được Plan/SHA hợp lệ; chưa publish.')
          }
          env.FRONTEND_PUBLICATION_SHA = planned.substring(0, boundary)
          env.FRONTEND_PUBLICATION_REVIEW = planned.substring(boundary + 1)
          echo env.FRONTEND_PUBLICATION_REVIEW
        }
      }
    }

    stage('Approve frontend publication') {
      when { expression { params.PUBLISH_FRONTEND } }
      options { timeout(time: 10, unit: 'MINUTES') }
      steps {
        input id: 'frontend-ecr-publication', message: env.FRONTEND_PUBLICATION_REVIEW,
          ok: 'Publish candidate ECR', submitter: 'admin'
      }
    }

    stage('Publish frontend candidate') {
      when { expression { params.PUBLISH_FRONTEND } }
      options { timeout(time: 12, unit: 'MINUTES') }
      steps {
        script {
          // Kiểm main lại sau lúc chờ duyệt; không chạy helper từ commit mới.
          def fresh = checkout scm
          if (fresh.GIT_COMMIT != env.CI_SOURCE_COMMIT) {
            error('Main đã đổi sau Plan; chưa publish, cần build/Plan mới.')
          }
        }
        sh 'python3 ci/jenkins-frontend-publish.py --action apply --plan-sha "$FRONTEND_PUBLICATION_SHA"'
      }
    }

    stage('Verify frontend publication') {
      when { expression { params.PUBLISH_FRONTEND } }
      options { timeout(time: 3, unit: 'MINUTES') }
      steps {
        sh 'python3 ci/jenkins-frontend-publish.py --action verify --plan-sha "$FRONTEND_PUBLICATION_SHA"'
      }
    }
    stage('RAG publication plan') {
      when { expression { params.PUBLISH_RAG_IMAGE } }
      options { timeout(time: 20, unit: 'MINUTES') }
      steps {
        script {
          // Dùng summary do cùng lượt build ghi ngoài artifact directory; không parse JSON trong Groovy sandbox.
          def fresh = checkout scm
          if (fresh.GIT_COMMIT != env.CI_SOURCE_COMMIT) {
            error('Source main đã đổi sau build; dừng trước Plan và chạy build mới.')
          }

          def runDir = sh(returnStdout: true, script: '''
            set -eu
            RAG_BUILD_RESULT_FILE=".ci-rag-review/build-${BUILD_NUMBER}-image.json" \
            RAG_EXPECTED_COMMIT="$CI_SOURCE_COMMIT" \
            python3 -c 'import json,os,re; d=json.load(open(os.environ["RAG_BUILD_RESULT_FILE"],encoding="utf-8")); p=d.get("artifacts"); assert d.get("status")=="PASS" and d.get("scope")=="rag_build_scan_only" and d.get("source_commit")==os.environ["RAG_EXPECTED_COMMIT"] and d.get("high_critical")==0 and all(d.get(k) is False for k in ("published","model_called","runtime_smoke_verified","quality_verified")) and isinstance(p,str) and re.fullmatch(r"/var/lib/jenkins-agent/rag-image-reviews/run-[A-Za-z0-9_-]+",p); print(p)'
          ''').trim()
          def ociFile = ".ci-rag-review/build-${env.BUILD_NUMBER}-oci.json"
          // Artifact build root có thể do provisioning tạo sẵn và không thuộc user
          // Jenkins. OCI phải được tạo trong thư mục riêng của user agent.
          def ociRoot = sh(returnStdout: true, script: 'printf "%s/.cache/nt548/rag-image-reviews" "$HOME"').trim()
          withEnv(["RAG_RUN_DIR=${runDir}", "RAG_OCI_OUTPUT=${ociFile}",
                   "RAG_OCI_ROOT=${ociRoot}",
                   "RAG_EXPECTED_COMMIT=${env.CI_SOURCE_COMMIT}"]) {
            def candidateDir = sh(returnStdout: true, script: '''
              set -eu
              set -C
              umask 077
              mkdir -p "$RAG_OCI_ROOT"
              python3 ci/prepare-frontend-oci.py --image-kind rag \
                --run-dir "$RAG_RUN_DIR" \
                --output-root "$RAG_OCI_ROOT" \
                --expected-commit "$RAG_EXPECTED_COMMIT" > "$RAG_OCI_OUTPUT"
              RAG_OCI_OUTPUT="$RAG_OCI_OUTPUT" RAG_RUN_DIR="$RAG_RUN_DIR" RAG_OCI_ROOT="$RAG_OCI_ROOT" \
              RAG_EXPECTED_COMMIT="$RAG_EXPECTED_COMMIT" \
              python3 -c 'import json,os; d=json.load(open(os.environ["RAG_OCI_OUTPUT"],encoding="utf-8")); p=d.get("candidate_dir"); root=os.environ["RAG_OCI_ROOT"].rstrip("/"); assert d.get("status")=="RAG_OCI_PREPARED" and d.get("image_kind")=="rag" and d.get("source_commit")==os.environ["RAG_EXPECTED_COMMIT"] and d.get("source_run_dir")==os.environ["RAG_RUN_DIR"] and all(d.get(k) is False for k in ("aws_called","pushed","model_called","quality_verified","runtime_smoke_verified")) and isinstance(p,str) and p.startswith(root + "/oci-"); print(p)'
            ''').trim()
            env.RAG_OCI_DIR = candidateDir
          }
          echo readFile(file: ociFile).trim()

          def planFile = ".ci-rag-review/build-${env.BUILD_NUMBER}-publish-plan.json"
          def receipt = "${ociRoot}/publish-plan-jenkins-${env.BUILD_NUMBER}.json"
          withEnv(["RAG_RUN_DIR=${runDir}", "RAG_OCI_DIR=${env.RAG_OCI_DIR}",
                   "RAG_PLAN_FILE=${planFile}", "RAG_RECEIPT=${receipt}",
                   "RAG_EXPECTED_COMMIT=${env.CI_SOURCE_COMMIT}"]) {
            def planValues = sh(returnStdout: true, script: '''
              set -eu
              set -C
              python3 ci/publish-rag-ecr.py --action plan --repo "$PWD" \
                --run-dir "$RAG_RUN_DIR" --oci-dir "$RAG_OCI_DIR" \
                --candidate-commit "$RAG_EXPECTED_COMMIT" --main-commit "$RAG_EXPECTED_COMMIT" \
                --receipt "$RAG_RECEIPT" > "$RAG_PLAN_FILE"
              RAG_PLAN_FILE="$RAG_PLAN_FILE" RAG_EXPECTED_COMMIT="$RAG_EXPECTED_COMMIT" \
              python3 -c 'import json,os,re; d=json.load(open(os.environ["RAG_PLAN_FILE"],encoding="utf-8")); sha=d.get("plan_sha256"); tag=d.get("tag"); digest=d.get("registry_digest"); assert d.get("status")=="RAG_PUBLISH_PLAN_READY" and d.get("pushed") is False and d.get("remote_main_freshness_verified") is False and d.get("jenkins_job_success_verified") is False and tag=="rag-"+os.environ["RAG_EXPECTED_COMMIT"][:12] and isinstance(sha,str) and re.fullmatch(r"[a-f0-9]{64}",sha) and isinstance(digest,str) and re.fullmatch(r"sha256:[a-f0-9]{64}",digest) and type(d.get("already_present")) is bool; print("\t".join((sha,tag,digest,str(d["already_present"]).lower())))'
            ''').trim().tokenize('\t')
            if (planValues.size() != 4) {
              error('Không nhận được Plan ECR RAG có đủ SHA/tag/digest; chưa Apply.')
            }
            def plannedRaw = readFile(file: planFile).trim()
            env.RAG_PUBLICATION_RECEIPT = receipt
            env.RAG_PUBLICATION_SHA = planValues[0]
            env.RAG_PUBLICATION_TAG = planValues[1]
            env.RAG_PUBLICATION_DIGEST = planValues[2]
            env.RAG_PUBLICATION_REVIEW = """Jenkins ci-root-tests #${env.BUILD_NUMBER}
Commit: ${env.CI_SOURCE_COMMIT}
Repository: 685623625363.dkr.ecr.ap-southeast-2.amazonaws.com/nt548-g5-rag-api
Tag: ${env.RAG_PUBLICATION_TAG}
OCI manifest digest: ${env.RAG_PUBLICATION_DIGEST}
Plan SHA-256: ${env.RAG_PUBLICATION_SHA}
Tag đã có cùng digest: ${planValues[3]}
GitHub main freshness được Plan đánh dấu chưa xác minh độc lập; kiểm tra commit/nhánh trước khi duyệt.
Các test và scan trước đó đã đạt. Duyệt chỉ cho phép publish candidate ECR; không deploy, đổi ConfigMap/Secret, restore KB hay gọi model/Bedrock.
Abort hoặc hết hạn trước Apply thì không copy image."""
            echo plannedRaw
            echo env.RAG_PUBLICATION_REVIEW
          }
        }
      }
    }

    stage('Approve RAG ECR publication') {
      when { expression { params.PUBLISH_RAG_IMAGE } }
      options { timeout(time: 10, unit: 'MINUTES') }
      steps {
        input id: 'rag-ecr-publication', message: env.RAG_PUBLICATION_REVIEW,
          ok: 'Apply RAG ECR Plan', submitter: 'admin'
      }
    }

    stage('Apply RAG ECR publication') {
      when { expression { params.PUBLISH_RAG_IMAGE } }
      options { timeout(time: 12, unit: 'MINUTES') }
      steps {
        script {
          // Dừng nếu Pipeline SCM đổi source trong lúc chờ người duyệt.
          def fresh = checkout scm
          if (fresh.GIT_COMMIT != env.CI_SOURCE_COMMIT) {
            error('Source main đã đổi sau Plan; chưa Apply, cần build/Plan mới.')
          }
          def applyFile = ".ci-rag-review/build-${env.BUILD_NUMBER}-publish-apply.json"
          withEnv(["RAG_APPLY_FILE=${applyFile}", "RAG_EXPECTED_DIGEST=${env.RAG_PUBLICATION_DIGEST}",
                   "RAG_EXPECTED_TAG=${env.RAG_PUBLICATION_TAG}"]) {
            sh '''
              set -eu
              set -C
              python3 ci/publish-rag-ecr.py --action apply \
                --receipt "$RAG_PUBLICATION_RECEIPT" --plan-sha "$RAG_PUBLICATION_SHA" > "$RAG_APPLY_FILE"
              RAG_RESULT_FILE="$RAG_APPLY_FILE" RAG_EXPECTED_DIGEST="$RAG_EXPECTED_DIGEST" \
              RAG_EXPECTED_TAG="$RAG_EXPECTED_TAG" \
              python3 -c 'import json,os; d=json.load(open(os.environ["RAG_RESULT_FILE"],encoding="utf-8")); assert d.get("status")=="RAG_ECR_MANIFEST_VERIFIED" and d.get("registry_digest")==os.environ["RAG_EXPECTED_DIGEST"] and d.get("tag")==os.environ["RAG_EXPECTED_TAG"] and d.get("deployed") is False and d.get("model_called") is False and d.get("quality_verified") is False and d.get("runtime_smoke_verified") is False and d.get("release_eligible") is False'
              cat "$RAG_APPLY_FILE"
            '''
          }
        }
      }
    }

    stage('Verify RAG ECR publication') {
      when { expression { params.PUBLISH_RAG_IMAGE } }
      options { timeout(time: 3, unit: 'MINUTES') }
      steps {
        script {
          def verifyFile = ".ci-rag-review/build-${env.BUILD_NUMBER}-publish-verify.json"
          withEnv(["RAG_VERIFY_FILE=${verifyFile}", "RAG_EXPECTED_DIGEST=${env.RAG_PUBLICATION_DIGEST}",
                   "RAG_EXPECTED_TAG=${env.RAG_PUBLICATION_TAG}",
                   "RAG_EXPECTED_IMAGE=685623625363.dkr.ecr.ap-southeast-2.amazonaws.com/nt548-g5-rag-api@${env.RAG_PUBLICATION_DIGEST}"]) {
            sh '''
              set -eu
              set -C
              python3 ci/publish-rag-ecr.py --action verify \
                --receipt "$RAG_PUBLICATION_RECEIPT" --plan-sha "$RAG_PUBLICATION_SHA" > "$RAG_VERIFY_FILE"
              RAG_RESULT_FILE="$RAG_VERIFY_FILE" RAG_EXPECTED_DIGEST="$RAG_EXPECTED_DIGEST" \
              RAG_EXPECTED_TAG="$RAG_EXPECTED_TAG" RAG_EXPECTED_IMAGE="$RAG_EXPECTED_IMAGE" \
              python3 -c 'import json,os; d=json.load(open(os.environ["RAG_RESULT_FILE"],encoding="utf-8")); assert d.get("status")=="RAG_ECR_MANIFEST_VERIFIED" and d.get("registry_digest")==os.environ["RAG_EXPECTED_DIGEST"] and d.get("tag")==os.environ["RAG_EXPECTED_TAG"] and d.get("image")==os.environ["RAG_EXPECTED_IMAGE"] and d.get("deployed") is False and d.get("model_called") is False and d.get("quality_verified") is False and d.get("runtime_smoke_verified") is False and d.get("release_eligible") is False and d.get("jenkins_job_success_verified") is False'
              cat "$RAG_VERIFY_FILE"
            '''
          }
        }
      }
    }
  }

  post {
    always {
      archiveArtifacts artifacts: ".ci-frontend-publication/build-${env.BUILD_NUMBER}-*.json,.ci-rag-review/build-${env.BUILD_NUMBER}-*.json", allowEmptyArchive: true
    }
  }
}
