// Job dùng "Pipeline script from SCM" để cung cấp biến scm.
// Giai đoạn này kiểm root và RAG prototype bằng fixture/mock; không dùng AWS/model secrets hay deploy.
pipeline {
  agent { label 'ci-linux' }

  options {
    timeout(time: 10, unit: 'MINUTES')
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
        // Chưa build/push image ở stage này; Jenkins không deploy Kubernetes.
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
  }
}
