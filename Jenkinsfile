// Delivery pipeline (M14). PLACEHOLDER: the stages are filled in during the platform phase.
// GitHub Actions protects main; Jenkins delivers merged code and runs the nightly evaluation.
// Jenkins on a laptop cannot receive GitHub webhooks: use SCM polling (every 2 minutes) or a tunnel.
pipeline {
  agent any
  triggers {
    pollSCM('H/2 * * * *')
    cron('H 2 * * *')   // nightly full evaluation
  }
  environment {
    TAG = "${env.GIT_COMMIT ? env.GIT_COMMIT.take(7) : 'local'}"
  }
  stages {
    stage('Checkout') { steps { checkout scm } }
    stage('Test')     { steps { echo 'TODO: pip install -r requirements-dev.txt && pytest' } }
    stage('Build')    { steps { echo 'TODO: docker build one image per module, tagged $TAG' } }
    stage('Push')     { steps { echo 'TODO: ./scripts/push_images.sh $TAG' } }
    stage('Deploy')   { steps { echo 'TODO: kubectl set image ... -n idea-validator' } }
    stage('Smoke')    { steps { echo 'TODO: ./scripts/smoke_test.sh' } }
    stage('Eval') {
      when { triggeredBy 'TimerTrigger' }
      steps { echo 'TODO: kubectl apply -f k8s/eval-job.yaml && ./scripts/check_eval.sh' }
    }
  }
  post {
    failure { echo 'Pipeline failed, nothing promoted' }
  }
}
