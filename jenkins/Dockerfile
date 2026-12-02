# Jenkins for the delivery pipeline (Guide Section 8.2), run on the developer's machine:
#   docker build -t iv-jenkins jenkins/
#   see jenkins/README.md for the docker run command (JENKINS_HOME on D:).
# It drives the host's Docker (socket mount) and the k3d cluster (kubeconfig credential).
FROM jenkins/jenkins:2.528.2-lts-jdk21
USER root
ARG KUBECTL_VERSION=v1.34.1
RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 python3-venv python3-pip curl ca-certificates \
       docker.io \
    && rm -rf /var/lib/apt/lists/* \
    && curl -fsSLo /usr/local/bin/kubectl "https://dl.k8s.io/release/${KUBECTL_VERSION}/bin/linux/amd64/kubectl" \
    && chmod +x /usr/local/bin/kubectl
COPY plugins.txt /usr/share/jenkins/ref/plugins.txt
RUN jenkins-plugin-cli --plugin-file /usr/share/jenkins/ref/plugins.txt
COPY casc.yaml /usr/share/jenkins/ref/casc.yaml
ENV CASC_JENKINS_CONFIG=/usr/share/jenkins/ref/casc.yaml \
    JAVA_OPTS="-Djenkins.install.runSetupWizard=false -Xmx768m"
# Root inside the container so the pipeline can use the mounted Docker socket on Docker
# Desktop; the UI is published on 127.0.0.1 only (local demo, see README).
