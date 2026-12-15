pipeline {
    agent any

    options {
        timestamps()                                  // time on every log line
        timeout(time: 30, unit: 'MINUTES')            // never hang forever
        buildDiscarder(logRotator(numToKeepStr: '10'))
        disableConcurrentBuilds()                     // one deploy at a time
    }

    environment {
        DOCKER_CREDS_ID = 'docker-hub-credentials'
        AWS_CREDS_ID    = 'aws-jenkins-deployer'
        AWS_REGION      = 'us-east-1'
        CLUSTER_NAME    = 'thoughtful-pop-wardrobe'
        BACKEND_REPO    = 'rmcloudnet/python-backend'
        FRONTEND_REPO   = 'rmcloudnet/nginx-frontend'
    }

    stages {
        stage('Checkout') {
            steps {
                checkout scm      // uses the repo/branch configured on the job
                script {
                    env.GIT_SHORT = sh(returnStdout: true, script: 'git rev-parse --short HEAD').trim()
                    env.IMAGE_TAG = "${env.BUILD_NUMBER}-${env.GIT_SHORT}"
                }
                echo "Commit ${env.GIT_SHORT} -> image tag ${env.IMAGE_TAG}"
            }
        }

        stage('Verify tools') {
            steps {
                sh 'docker --version && docker buildx version && kubectl version --client && aws --version'
            }
        }

        stage('Static checks') {
            parallel {                                // these two run at the same time
                stage('Dockerfile lint') {
                    steps {
                        // advisory: prints warnings but never fails the build
                        sh 'docker run --rm -i hadolint/hadolint < backend/Dockerfile || true'
                        sh 'docker run --rm -i hadolint/hadolint < frontend/Dockerfile || true'
                    }
                }
                stage('Python syntax') {
                    steps {
                        sh 'docker run --rm -v "$PWD/backend":/app -w /app python:3-slim python -m compileall -q .'
                    }
                }
            }
        }

        stage('Unit tests') {
            // only runs if the repo actually has a tests folder; adjust to your layout
            when { expression { fileExists('backend/tests') } }
            steps {
                sh '''
                  docker run --rm -v "$PWD/backend":/app -w /app python:3-slim \
                    sh -c "pip install -q -r requirements.txt pytest && pytest -q"
                '''
            }
        }

        stage('Build images') {
            steps {
                // unique tag (traceable, rollback-able) + latest (what your manifests use)
                sh '''
                  docker build --no-cache --platform linux/amd64 --provenance=false \
                    -t ${BACKEND_REPO}:${IMAGE_TAG} -t ${BACKEND_REPO}:latest ./backend
                  docker build --no-cache --platform linux/amd64 --provenance=false \
                    -t ${FRONTEND_REPO}:${IMAGE_TAG} -t ${FRONTEND_REPO}:latest ./frontend
                '''
            }
        }

        stage('Security scan (report only)') {
            steps {
                // findings mark the stage yellow (UNSTABLE) instead of failing the build
                catchError(buildResult: 'SUCCESS', stageResult: 'UNSTABLE') {
                    sh '''
                      for img in ${BACKEND_REPO}:${IMAGE_TAG} ${FRONTEND_REPO}:${IMAGE_TAG}; do
                        docker run --rm -v /var/run/docker.sock:/var/run/docker.sock \
                          aquasec/trivy:latest image --scanners vuln --ignore-unfixed --severity HIGH,CRITICAL --exit-code 1 $img
                      done
                    '''
                }
            }
        }

        stage('Push to Docker Hub') {
            steps {
                withCredentials([usernamePassword(credentialsId: DOCKER_CREDS_ID,
                                                  usernameVariable: 'DH_USER', passwordVariable: 'DH_PASS')]) {
                    sh '''
                      echo "$DH_PASS" | docker login -u "$DH_USER" --password-stdin
                      docker push ${BACKEND_REPO}:${IMAGE_TAG}
                      docker push ${BACKEND_REPO}:latest
                      docker push ${FRONTEND_REPO}:${IMAGE_TAG}
                      docker push ${FRONTEND_REPO}:latest
                    '''
                }
            }
        }

        stage('Deploy to EKS') {
            steps {
                withCredentials([usernamePassword(credentialsId: AWS_CREDS_ID,
                                                  usernameVariable: 'AWS_ACCESS_KEY_ID',
                                                  passwordVariable: 'AWS_SECRET_ACCESS_KEY')]) {
                    sh '''
                      export KUBECONFIG="$WORKSPACE/kubeconfig"     # per-build kubeconfig
                      aws eks update-kubeconfig --name ${CLUSTER_NAME} --region ${AWS_REGION}
                      kubectl get nodes

                      cd k8s
                      kubectl apply -f .
                      kubectl rollout restart deployment backend
                      kubectl rollout restart deployment frontend

                      # wait for the new pods; fails the build if they never become Ready
                      kubectl rollout status deployment backend  --timeout=180s
                      kubectl rollout status deployment frontend --timeout=180s

                      kubectl get pods -o wide
                      kubectl get svc
                    '''
                }
            }
        }
    }

    post {
        always {
            sh 'docker logout || true'
            sh 'docker image prune -af --filter "until=24h" || true'   // keep the disk from filling
        }
        success { echo "Deployed ${env.IMAGE_TAG} to ${env.CLUSTER_NAME}" }
        failure { echo 'Failed: open Stage View and find the red stage, then read its log.' }
    }
}
