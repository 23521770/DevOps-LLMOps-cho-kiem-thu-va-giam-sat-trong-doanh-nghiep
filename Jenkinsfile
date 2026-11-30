// Job dùng "Pipeline script from SCM" để cung cấp biến scm.
// Kiểm source và build/scan frontend; không dùng AWS/model secrets hay deploy.
pipeline {
  agent { label 'ci-linux' }

  options {
    // Bao gồm cold build + scan; từng stage image vẫn có timeout riêng.
    timeout(time: 45, unit: 'MINUTES')
    skipDefaultCheckout()
  }

  stages {
    stage('Checkout') {
      steps {
        // Lấy đúng commit và credential đọc repo do job Jenkins khai báo.
        checkout scm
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
        sh '''
          set -eu
          commit="$(git rev-parse --verify 'HEAD^{commit}')"
          python3 ci/build-scan-frontend.py \
            --action run \
            --repo "$PWD" \
            --expected-commit "$commit" \
            --buildctl /opt/jenkins/tools/buildkit-0.35.0/bin/buildctl \
            --trivy /opt/jenkins/tools/trivy-0.76.2/trivy
        '''
      }
    }
  }
}
