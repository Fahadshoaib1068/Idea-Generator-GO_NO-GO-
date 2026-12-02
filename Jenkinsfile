// Delivery pipeline (M14, Guide Section 8.2). GitHub Actions protects main; Jenkins
// delivers merged code and runs the nightly evaluation. A failure stops the
// pipeline and nothing is promoted.
//
// Jenkins on a laptop cannot receive GitHub webhooks: SCM polling every 2 minutes.
// Run Jenkins in a container with access to Docker. Credentials (registry login,
// GROQ_API_KEY, kubeconfig) are Jenkins credentials, never in the repository.
pipeline {
  agent any
  options { timestamps(); disableConcurrentBuilds() }
  triggers {
    pollSCM('H/2 * * * *')
    cron('H 2 * * *')   // nightly full evaluation
  }
  environment {
    TAG = "${env.GIT_COMMIT ? env.GIT_COMMIT.take(7) : 'local'}"
    REGISTRY = "${env.REGISTRY ?: 'localhost:5000'}"
  }
  stages {
    stage('Checkout') { steps { checkout scm } }

    stage('Test') {
      steps {
        sh '''
          python3 -m venv .ci-venv && . .ci-venv/bin/activate
          pip install -q -r requirements-dev.txt
          ruff check . && mypy && pytest -q
        '''
      }
    }

    stage('Build') {
      steps { sh './scripts/build_images.sh "$TAG" "$REGISTRY"' }
    }

    stage('Push') {
      steps {
        withCredentials([usernamePassword(credentialsId: 'registry',
                                          usernameVariable: 'REG_USER', passwordVariable: 'REG_PASS')]) {
          sh 'echo "$REG_PASS" | docker login "$REGISTRY" -u "$REG_USER" --password-stdin'
          sh './scripts/push_images.sh "$TAG" "$REGISTRY"'
        }
      }
    }

    stage('Smoke') {
      // The freshly built images, started together with docker compose.
      steps { sh 'TAG="$TAG" REGISTRY="$REGISTRY" ./scripts/smoke_test.sh' }
    }

    stage('Deploy') {
      // Rolling update on the test cluster: added in the platform (Kubernetes) phase.
      when { expression { return env.DEPLOY_TO_K8S == 'true' } }
      steps {
        withCredentials([file(credentialsId: 'kubeconfig', variable: 'KUBECONFIG')]) {
          sh 'kubectl set image deploy/gateway gateway="$REGISTRY/gateway:$TAG" -n idea-validator'
          sh 'kubectl rollout status deploy/gateway -n idea-validator --timeout=180s'
        }
      }
    }

    stage('Eval') {
      when { triggeredBy 'TimerTrigger' }
      steps {
        sh '''
          . .ci-venv/bin/activate
          ./scripts/check_eval.sh
        '''
        archiveArtifacts artifacts: 'eval/results/*.json', allowEmptyArchive: true
      }
    }
  }
  post {
    failure { echo 'Pipeline failed, nothing promoted' }
    always { sh 'docker compose -f docker-compose.app.yml -p iv-smoke down -v || true' }
  }
}
