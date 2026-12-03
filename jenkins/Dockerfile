# Jenkins for the delivery pipeline (Guide Section 8.2), run on the developer's machine:
#   docker build -t iv-jenkins jenkins/
#   see jenkins/README.md for the docker run command (JENKINS_HOME on D:).
# It drives the host's Docker (socket mount) and the k3d cluster (kubeconfig credential).
FROM jenkins/jenkins:2.528.2-lts-jdk21
USER root
ARG KUBECTL_VERSION=v1.34.1
ARG DOCKER_CLI_VERSION=27.5.1
# Docker CLI only (static binary): the daemon is the host's, through the mounted socket.
RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 python3-venv python3-pip curl ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && curl -fsSL "https://download.docker.com/linux/static/stable/x86_64/docker-${DOCKER_CLI_VERSION}.tgz" \
       | tar -xz -C /usr/local/bin --strip-components=1 docker/docker \
    && curl -fsSLo /usr/local/bin/kubectl "https://dl.k8s.io/release/${KUBECTL_VERSION}/bin/linux/amd64/kubectl" \
    && chmod +x /usr/local/bin/kubectl
COPY plugins.txt /usr/share/jenkins/ref/plugins.txt
RUN jenkins-plugin-cli --plugin-file /usr/share/jenkins/ref/plugins.txt
COPY casc.yaml /usr/share/jenkins/ref/casc.yaml
ENV CASC_JENKINS_CONFIG=/usr/share/jenkins/ref/casc.yaml \
    JAVA_OPTS="-Djenkins.install.runSetupWizard=false -Xmx768m"
# Root inside the container so the pipeline can use the mounted Docker socket on Docker
# Desktop; the UI is published on 127.0.0.1 only (local demo, see README).
