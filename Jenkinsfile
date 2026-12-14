pipeline {
    agent any

    options {
        timestamps()
        disableConcurrentBuilds()
        buildDiscarder(logRotator(numToKeepStr: '10'))
    }

    environment {
        REGISTRY            = "${env.INFRAWATCH_REGISTRY ?: 'docker.io'}"
        IMAGE_REPO          = 'infrawatch'
        APP_DIR_REMOTE      = '/home/ubuntu/infrawatch-monitoring'
        REMOTE_USER         = 'ubuntu'
        DOCKER_BUILDKIT     = '1'
        SSH_KNOWN_HOSTS     = "${env.JENKINS_HOME}/.ssh/known_hosts"
        EC2_REGISTRY_CRED   = 'infrawatch-registry'
        EC2_SSH_CRED        = 'infrawatch-ec2-ssh'
        EC2_HOST_CRED       = 'infrawatch-ec2-host'
    }

    stages {
        stage('Checkout') {
            steps {
                checkout scm
                script {
                    env.GIT_COMMIT_SHORT = sh(
                        script: 'git rev-parse --short=12 HEAD',
                        returnStdout: true
                    ).trim()
                    env.GIT_BRANCH_NAME = sh(
                        script: 'git rev-parse --abbrev-ref HEAD',
                        returnStdout: true
                    ).trim()
                }
                echo "Checked out branch '${env.GIT_BRANCH_NAME}' at commit '${env.GIT_COMMIT_SHORT}'"
            }
        }

        stage('Test') {
            steps {
                sh '''
                    set -euo pipefail
                    CI_NET="infrawatch-ci-net-${BUILD_NUMBER}"
                    CI_DB="infrawatch-ci-db-${BUILD_NUMBER}"
                    CI_APP="infrawatch-ci-app-${BUILD_NUMBER}"

                    cleanup() {
                        docker rm -f "${CI_APP}" "${CI_DB}" >/dev/null 2>&1 || true
                        docker network rm "${CI_NET}" >/dev/null 2>&1 || true
                    }
                    trap cleanup EXIT

                    rm -rf test-results
                    mkdir -p test-results

                    docker network create "${CI_NET}"
                    docker run -d \
                        --name "${CI_DB}" \
                        --network "${CI_NET}" \
                        -e POSTGRES_USER=infrawatch_test \
                        -e POSTGRES_PASSWORD=ci_test_password \
                        -e POSTGRES_DB=infrawatch_test \
                        postgres:16-alpine

                    for i in $(seq 1 20); do
                        if docker exec "${CI_DB}" pg_isready -U infrawatch_test -d infrawatch_test >/dev/null 2>&1; then
                            break
                        fi
                        sleep 1
                    done
                    docker exec "${CI_DB}" pg_isready -U infrawatch_test -d infrawatch_test

                    docker create \
                        --name "${CI_APP}" \
                        --network "${CI_NET}" \
                        -w /app \
                        -e TEST_DATABASE_URL="postgresql+psycopg://infrawatch_test:ci_test_password@${CI_DB}:5432/infrawatch_test" \
                        python:3.12-slim \
                        sh -c "pip install --no-cache-dir -r requirements.txt && mkdir -p test-results && pytest --junitxml=test-results/junit.xml"

                    docker cp "${WORKSPACE}/." "${CI_APP}:/app"
                    docker start -a "${CI_APP}"
                    docker cp "${CI_APP}:/app/test-results/junit.xml" "${WORKSPACE}/test-results/junit.xml"
                '''
            }
        }

        stage('Docker Build') {
            steps {
                withCredentials([
                    usernamePassword(
                        credentialsId: "${env.EC2_REGISTRY_CRED}",
                        usernameVariable: 'REG_USER',
                        passwordVariable: 'REG_PASS'
                    )
                ]) {
                    script {
                        def owner = sh(
                            script: 'printf "%s" "$REG_USER" | tr "[:upper:]" "[:lower:]"',
                            returnStdout: true
                        ).trim()
                        env.IMAGE_BASE = "${env.REGISTRY}/${owner}/${env.IMAGE_REPO}"
                        env.IMAGE_TAG = "${env.IMAGE_BASE}:${env.GIT_COMMIT_SHORT}"
                        env.IMAGE_LATEST = "${env.IMAGE_BASE}:latest"
                    }
                    sh '''
                        set -euo pipefail
                        docker build \
                            -f docker/Dockerfile \
                            -t "${IMAGE_TAG}" \
                            -t "${IMAGE_LATEST}" \
                            .
                    '''
                }
            }
        }

        stage('Docker Push') {
            steps {
                withCredentials([
                    usernamePassword(
                        credentialsId: "${env.EC2_REGISTRY_CRED}",
                        usernameVariable: 'REG_USER',
                        passwordVariable: 'REG_PASS'
                    )
                ]) {
                    sh '''
                        set -euo pipefail
                        trap 'docker logout "${REGISTRY}" >/dev/null 2>&1 || true' EXIT
                        printf '%s\\n' "${REG_PASS}" | docker login "${REGISTRY}" -u "${REG_USER}" --password-stdin
                        docker push "${IMAGE_TAG}"
                        docker push "${IMAGE_LATEST}"
                    '''
                }
            }
        }

        stage('Deploy') {
            steps {
                withCredentials([
                    string(credentialsId: "${env.EC2_HOST_CRED}", variable: 'EC2_HOST'),
                    usernamePassword(
                        credentialsId: "${env.EC2_REGISTRY_CRED}",
                        usernameVariable: 'REG_USER',
                        passwordVariable: 'REG_PASS'
                    )
                ]) {
                    sshagent(credentials: ["${env.EC2_SSH_CRED}"]) {
                        sh '''
                            set -euo pipefail
                            if [ ! -f "${SSH_KNOWN_HOSTS}" ] || ! ssh-keygen -F "${EC2_HOST}" -f "${SSH_KNOWN_HOSTS}" >/dev/null 2>&1; then
                                echo "ERROR: Pinned SSH host key for ${EC2_HOST} not found in ${SSH_KNOWN_HOSTS}." >&2
                                echo "Run ssh-keyscan -H <EC2_HOST> >> ~/.ssh/known_hosts inside jenkins_home first." >&2
                                exit 1
                            fi

                            SSH_OPTS="-o BatchMode=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=${SSH_KNOWN_HOSTS}"

                            printf '%s\\n' "${REG_PASS}" | ssh ${SSH_OPTS} "${REMOTE_USER}@${EC2_HOST}" \
                                "docker login '${REGISTRY}' -u '${REG_USER}' --password-stdin"

                            ssh ${SSH_OPTS} "${REMOTE_USER}@${EC2_HOST}" bash -s -- "${APP_DIR_REMOTE}" "${IMAGE_TAG}" <<'EOF'
set -euo pipefail
APP_DIR="$1"
NEW_IMAGE="$2"
ENV_FILE="${APP_DIR}/config/.env"
PREV_FILE="${APP_DIR}/config/.previous_image"

if [ ! -f "${ENV_FILE}" ]; then
    echo "ERROR: Production env file missing at ${ENV_FILE}" >&2
    exit 1
fi

if [ -d "${APP_DIR}/.git" ] && [ -z "$(git -C "${APP_DIR}" status --porcelain)" ]; then
    git -C "${APP_DIR}" pull --ff-only
fi

cd "${APP_DIR}/docker"

PREV_IMAGE="$(docker inspect --format='{{.Config.Image}}' infrawatch-api 2>/dev/null || true)"
if [ -n "${PREV_IMAGE}" ] && [ "${PREV_IMAGE}" != "${NEW_IMAGE}" ]; then
    printf '%s\\n' "${PREV_IMAGE}" > "${PREV_FILE}"
    chmod 600 "${PREV_FILE}"
fi

python3 - "${ENV_FILE}" "${NEW_IMAGE}" <<'PY'
import sys
env_path, new_image = sys.argv[1], sys.argv[2]
with open(env_path, "r", encoding="utf-8") as f:
    lines = [line for line in f.read().splitlines() if not line.startswith("INFRAWATCH_IMAGE=")]
lines.append(f"INFRAWATCH_IMAGE={new_image}")
with open(env_path, "w", encoding="utf-8") as f:
    f.write("\\n".join(lines) + "\\n")
PY
chmod 600 "${ENV_FILE}"
ln -sf "${ENV_FILE}" "${APP_DIR}/docker/.env"

docker compose -f docker-compose.yml -f docker-compose.prod.yml pull api
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --no-build --no-deps api
docker logout >/dev/null 2>&1 || true
EOF
                        '''
                    }
                }
            }
        }

        stage('Health Check') {
            steps {
                withCredentials([
                    string(credentialsId: "${env.EC2_HOST_CRED}", variable: 'EC2_HOST')
                ]) {
                    sshagent(credentials: ["${env.EC2_SSH_CRED}"]) {
                        sh '''
                            set -euo pipefail
                            SSH_OPTS="-o BatchMode=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=${SSH_KNOWN_HOSTS}"

                            ssh ${SSH_OPTS} "${REMOTE_USER}@${EC2_HOST}" bash -s -- "${APP_DIR_REMOTE}" "${IMAGE_TAG}" <<'EOF'
set -euo pipefail
APP_DIR="$1"
DEPLOYED_IMAGE="$2"
ENV_FILE="${APP_DIR}/config/.env"
PREV_FILE="${APP_DIR}/config/.previous_image"

check_health() {
    for _ in $(seq 1 15); do
        STATUS="$(docker inspect --format='{{.State.Health.Status}}' infrawatch-api 2>/dev/null || echo 'missing')"
        if [ "${STATUS}" = "healthy" ] && curl -fsS http://127.0.0.1:8000/health >/dev/null 2>&1; then
            return 0
        fi
        sleep 3
    done
    return 1
}

if check_health; then
    echo "Health check passed for ${DEPLOYED_IMAGE}."
    curl -fsS http://127.0.0.1:8000/health
    echo ""
    exit 0
fi

echo "ERROR: Health check failed for ${DEPLOYED_IMAGE}. Attempting rollback..." >&2
cd "${APP_DIR}/docker"
docker compose logs --tail=30 api >&2 || true

if [ -f "${PREV_FILE}" ]; then
    PREV_IMAGE="$(cat "${PREV_FILE}")"
    if [ -n "${PREV_IMAGE}" ] && [ "${PREV_IMAGE}" != "${DEPLOYED_IMAGE}" ]; then
        python3 - "${ENV_FILE}" "${PREV_IMAGE}" <<'PY'
import sys
env_path, prev_image = sys.argv[1], sys.argv[2]
with open(env_path, "r", encoding="utf-8") as f:
    lines = [line for line in f.read().splitlines() if not line.startswith("INFRAWATCH_IMAGE=")]
lines.append(f"INFRAWATCH_IMAGE={prev_image}")
with open(env_path, "w", encoding="utf-8") as f:
    f.write("\\n".join(lines) + "\\n")
PY
        chmod 600 "${ENV_FILE}"
        docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --no-build --no-deps api
        if check_health; then
            echo "ROLLBACK SUCCEEDED: Restored previous image ${PREV_IMAGE}." >&2
        else
            echo "ROLLBACK FAILED: Previous image ${PREV_IMAGE} did not pass health check." >&2
        fi
    else
        echo "ROLLBACK SKIPPED: No distinct previous image recorded." >&2
    fi
else
    echo "ROLLBACK SKIPPED: Previous image file not found." >&2
fi

exit 1
EOF
                        '''
                    }
                }
            }
        }
    }

    post {
        always {
            junit allowEmptyResults: true, testResults: 'test-results/junit.xml'
        }
        success {
            echo "Pipeline succeeded. Deployed ${env.IMAGE_TAG} to EC2."
        }
        failure {
            echo "Pipeline failed. Review stage logs and rollback status above."
        }
    }
}
