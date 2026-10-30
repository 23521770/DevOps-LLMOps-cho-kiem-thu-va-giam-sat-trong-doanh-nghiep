// Job dùng "Pipeline script from SCM" để cung cấp biến scm.
// Giai đoạn này chỉ kiểm root Python tests; không dùng AWS/model secrets hay deploy.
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

    stage('Root Python tests') {
      steps {
        sh '''
          python3 -m venv .venv
          .venv/bin/python -m pip install --disable-pip-version-check -e '.[dev]'
          .venv/bin/python -m pytest -q
        '''
      }
    }
  }
}
