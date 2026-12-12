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

  // Job hiện tại chỉ trỏ main; SCM polling không mở webhook công khai.
  triggers {
    pollSCM('H/5 * * * *')
  }
  parameters {
    booleanParam(name: 'BUILD_RAG_IMAGE', defaultValue: false,
      description: 'Build/quét RAG CPU trên agent; chưa push, restore KB hoặc gọi model.')
    booleanParam(name: 'PUBLISH_FRONTEND', defaultValue: false,
      description: 'Chuẩn bị Plan ECR sau test/scan; vẫn phải duyệt Plan trong Jenkins trước khi push.')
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

    stage('Infrastructure automation checks') {
      options { timeout(time: 45, unit: 'MINUTES') }
      steps {
        // Dùng tool đã pin; fixture không gọi AWS. Job main hiện chưa cô lập PR lạ.
        sh '''
          .venv/bin/python -m pip install --disable-pip-version-check -r infrastructure/kubernetes/ansible/requirements-controller.txt
          .venv/bin/python -m pip check
          bash ci/run_jenkins_automation.sh
        '''
      }
    }

    stage('RAG quality gate replay') {
      steps {
        // PASS/FAIL/ERROR trên report lịch sử của Phú; không coi là chất lượng image mới.
        sh 'python3 ci/check-rag-quality.py --action replay --output ".ci-rag-review/build-${BUILD_NUMBER}-quality.json"'
      }
    }

    stage('RAG image build and scan') {
      when { expression { params.BUILD_RAG_IMAGE } }
      options { timeout(time: 45, unit: 'MINUTES') }
      steps {
        // Không cần Docker daemon hoặc model credential; build đúng Git objects.
        sh '''
          python3 ci/build-scan-rag.py --action run \
            --repo "$PWD" --expected-commit "$CI_SOURCE_COMMIT" \
            --buildctl /opt/jenkins/tools/buildkit-0.35.0/bin/buildctl \
            --trivy /opt/jenkins/tools/trivy-0.76.2/trivy \
            --summary-output ".ci-rag-review/build-${BUILD_NUMBER}-image.json"
        '''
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
  }

  post {
    always {
      archiveArtifacts artifacts: ".ci-frontend-publication/build-${env.BUILD_NUMBER}-*.json,.ci-rag-review/build-${env.BUILD_NUMBER}-*.json", allowEmptyArchive: true
    }
  }
}
