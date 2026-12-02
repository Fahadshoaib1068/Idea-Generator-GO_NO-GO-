# Jenkins (M14 delivery)

The image adds Docker CLI, kubectl and Python to the Jenkins LTS image. It installs the pipeline plugins and configures itself as code (`casc.yaml`). There is no setup wizard, and one job, `idea-validator`, runs the repository's `Jenkinsfile`.

```powershell
bash scripts/jenkins_up.sh      # builds the image, starts it, writes the kubeconfig credential
# open http://localhost:8090  ->  idea-validator  ->  Build with Parameters (BRANCH = dev)
```

- **Storage on D:**
  - `JENKINS_HOME` is `D:\Idea_Generator\jenkins_home`.
  - The kubeconfig is in `D:\Idea_Generator\jenkins_secrets\kubeconfig`, mounted read-only and read as the `kubeconfig` file credential.
- **Docker:** the pipeline builds with the host's Docker through the mounted socket and pushes to the k3d registry (`localhost:5055`). The cluster pulls from the same registry as `iv-registry:5000`.
- **Network:** the container joins the `k3d-idea-validator` network. It reaches the API server as `k3d-idea-validator-server-0:6443` and the Ingress as `k3d-idea-validator-serverlb`.
- **Security:** this is a local, unsecured instance, published on `127.0.0.1` only. It runs as root to use the Docker socket on Docker Desktop. Never expose it.
- **Resources:** limited to 1.5 CPUs and 1.5 GB of RAM, for a 4-thread laptop.
- **Triggers:** SCM polling every 2 minutes, because GitHub webhooks can't reach a laptop. There is also a nightly cron that adds the `Eval` stage.
