#!/usr/bin/env sh
# Start Jenkins for the delivery pipeline, with everything stored on D: (C: is full).
#   ./scripts/jenkins_up.sh            then open http://localhost:8090
# JENKINS_HOME and the kubeconfig live in D:/Idea_Generator, never in the repository.
set -eu
DATA="${IV_DATA:-D:/Idea_Generator}"
mkdir -p "$DATA/jenkins_home" "$DATA/jenkins_secrets"
# The cluster's kubeconfig, pointed at the k3d server by its name on the k3d network.
k3d kubeconfig get idea-validator \
  | sed 's#server: https://.*#server: https://k3d-idea-validator-server-0:6443#' \
  > "$DATA/jenkins_secrets/kubeconfig"
docker build -t iv-jenkins:2.528.2 jenkins/
docker rm -f iv-jenkins >/dev/null 2>&1 || true
MSYS_NO_PATHCONV=1 docker run -d --name iv-jenkins --restart unless-stopped \
  --user root --network k3d-idea-validator \
  -p 127.0.0.1:8090:8080 \
  -v "$DATA/jenkins_home:/var/jenkins_home" \
  -v "$DATA/jenkins_secrets/kubeconfig:/run/secrets/kubeconfig:ro" \
  -v //var/run/docker.sock:/var/run/docker.sock \
  --cpus 1.5 --memory 1536m \
  iv-jenkins:2.528.2
echo "Jenkins starting on http://localhost:8090 (job: idea-validator)"
