// Delivery pipeline (M14, Guide Section 8.2). GitHub Actions protects main; Jenkins
// delivers merged code to the test cluster and runs the nightly evaluation.
// A failure stops the pipeline: nothing after it runs, and a failed smoke test
// rolls the deployments back (kubectl rollout undo).
//
// Runs in the container from jenkins/ (README there): it uses the host's Docker through
// the mounted socket and the k3d cluster through the `kubeconfig` credential. Jenkins on
// a laptop cannot receive GitHub webhooks, so it polls the repository every 2 minutes.
pipeline {
  agent any
  options { timestamps(); disableConcurrentBuilds(); buildDiscarder(logRotator(numToKeepStr: '20')) }
  triggers {
    pollSCM('H/2 * * * *')
    cron('H 2 * * *')   // nightly full evaluation
  }
  environment {
    TAG = "${env.GIT_COMMIT ? env.GIT_COMMIT.take(7) : 'local'}"
    // Where the host's Docker pushes; the cluster pulls the same images as iv-registry:5000.
    REGISTRY = "${env.REGISTRY ?: 'localhost:5055'}"
    SMOKE_BASE = "${env.SMOKE_BASE ?: 'http://k3d-idea-validator-serverlb'}"
    PIP_CACHE_DIR = "${env.JENKINS_HOME}/pip-cache"
  }
  stages {
    stage('Checkout') { steps { checkout scm } }

    stage('Test') {
      steps {
        sh '''
          python3 -m venv .ci-venv && . .ci-venv/bin/activate
          pip install -q -r requirements-dev.txt
          ruff check . && mypy && pytest -q -p no:cacheprovider
        '''
      }
    }

    stage('Build') {
      steps { sh 'sh ./scripts/build_images.sh "$TAG" "$REGISTRY"' }
    }

    stage('Push') {
      steps { sh 'sh ./scripts/push_images.sh "$TAG" "$REGISTRY"' }
    }

    stage('Deploy') {
      steps {
        withCredentials([file(credentialsId: 'kubeconfig', variable: 'KUBECONFIG')]) {
          sh 'sh ./scripts/k8s_deploy.sh "$TAG"'
        }
      }
    }

    stage('Smoke') {
      steps {
        withCredentials([file(credentialsId: 'kubeconfig', variable: 'KUBECONFIG')]) {
          sh 'BASE="$SMOKE_BASE" PYTHON=python3 sh ./scripts/k8s_smoke.sh'
        }
      }
      post {
        failure {
          withCredentials([file(credentialsId: 'kubeconfig', variable: 'KUBECONFIG')]) {
            sh '''
              for d in $(kubectl -n idea-validator get deploy -o name); do
                kubectl -n idea-validator rollout undo "$d" || true
              done
            '''
          }
        }
      }
    }

    stage('Eval') {
      when { triggeredBy 'TimerTrigger' }
      steps {
        withCredentials([file(credentialsId: 'kubeconfig', variable: 'KUBECONFIG')]) {
          sh 'sh ./scripts/k8s_eval.sh "$TAG"'
        }
      }
    }
  }
  post {
    success { echo "Deployed ${env.TAG} to the test cluster" }
    failure { echo 'Pipeline failed, nothing promoted' }
  }
}
