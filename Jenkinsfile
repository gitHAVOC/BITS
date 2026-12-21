pipeline {
    agent any

    parameters {
        string(name: 'CHANGE_ID', defaultValue: '1', description: 'Framework change ID')
        string(name: 'APP_VERSION', defaultValue: 'v2', description: 'Target application version')
    }

    environment {
        FRAMEWORK_URL   = 'http://127.0.0.1:8000'
        SAMPLE_APP_URL  = 'http://127.0.0.1:9000'
        RISK_LEVEL      = ''
        APPROVAL_STATUS = 'NOT_REQUIRED'
        DEPLOY_STATUS   = 'NOT_STARTED'
        VERIFY_STATUS   = 'NOT_STARTED'
        ROLLBACK_STATUS = 'NOT_REQUIRED'
        DEPLOY_STARTED  = 'false'
    }

    stages {
        stage('Install Dependencies') {
            steps {
                sh 'python -m pip install -r requirements.txt'
            }
        }

        stage('Retrieve Risk Policy') {
            steps {
                script {
                    def response = sh(
                        script: "curl -fsS ${FRAMEWORK_URL}/api/changes/${params.CHANGE_ID}/policy",
                        returnStdout: true
                    ).trim()
                    def policy = readJSON(text: response)
                    env.RISK_LEVEL = policy.risk_level
                    echo "Risk level: ${env.RISK_LEVEL}"
                    echo "Required checks: ${policy.required_checks}"
                }
            }
        }

        stage('Risk-Based Validation') {
            steps {
                sh "python scripts/validate.py --change-id ${params.CHANGE_ID}"
            }
        }

        stage('Manual Approval') {
            when {
                expression { return env.RISK_LEVEL == 'HIGH' }
            }
            steps {
                script {
                    timeout(time: 10, unit: 'MINUTES') {
                        input(message: 'Approve HIGH-risk deployment?', ok: 'Approve')
                    }
                    env.APPROVAL_STATUS = 'APPROVED'
                }
            }
        }

        stage('Deployment') {
            steps {
                script {
                    env.DEPLOY_STARTED = 'true'
                    sh "python scripts/deploy.py deploy --version ${params.APP_VERSION} --url ${SAMPLE_APP_URL}"
                    env.DEPLOY_STATUS = 'SUCCESS'
                }
            }
        }

        stage('Post-Deployment Verification') {
            steps {
                sh "curl -fsS ${SAMPLE_APP_URL}/health"
                script {
                    env.VERIFY_STATUS = 'PASSED'
                }
            }
        }
    }

    post {
        success {
            script {
                sh """
                    curl -fsS -X POST ${FRAMEWORK_URL}/api/changes/${params.CHANGE_ID}/pipeline-runs \
                    -H 'Content-Type: application/json' \
                    -d '{
                        "build_status": "SUCCESS",
                        "approval_status": "'"${env.APPROVAL_STATUS}"'",
                        "deployment_status": "SUCCESS",
                        "verification_status": "PASSED",
                        "rollback_status": "NOT_REQUIRED",
                        "details": "Jenkins pipeline completed successfully"
                    }'
                """
            }
        }
        failure {
            script {
                if (env.DEPLOY_STARTED == 'true') {
                    sh "python scripts/deploy.py rollback --url ${SAMPLE_APP_URL} || true"
                    env.ROLLBACK_STATUS = 'ATTEMPTED'
                    env.DEPLOY_STATUS   = 'FAILED'
                    env.VERIFY_STATUS   = 'FAILED'
                }
                sh """
                    curl -fsS -X POST ${FRAMEWORK_URL}/api/changes/${params.CHANGE_ID}/pipeline-runs \
                    -H 'Content-Type: application/json' \
                    -d '{
                        "build_status": "FAILED",
                        "approval_status": "'"${env.APPROVAL_STATUS}"'",
                        "deployment_status": "'"${env.DEPLOY_STATUS}"'",
                        "verification_status": "'"${env.VERIFY_STATUS}"'",
                        "rollback_status": "'"${env.ROLLBACK_STATUS}"'",
                        "details": "Jenkins pipeline failed"
                    }' || true
                """
            }
        }
        aborted {
            echo 'Pipeline was aborted.'
        }
    }
}
