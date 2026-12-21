// Risk-Based Change Validation: declarative CI/CD pipeline.
//
// Stages: Setup -> Environment Checks -> Retrieve Risk Policy -> Risk-Based Validation
//         -> Manual Approval (HIGH only; approver + justification recorded) -> Gate Check
//         -> Deployment (gate re-checked, verify + auto-rollback inside scripts/deploy.py)
//         -> Post-Deployment Verification. The run is recorded exactly once, in post { always }.
//
// Requires: Pipeline plugin, Python 3.9+ on the agent, framework API and sample app reachable.
// Runs on Unix (sh) and Windows (bat) agents. No Pipeline Utility Steps plugin needed:
// all JSON is produced and parsed by scripts/fwctl.py.

// Mutable run state. Declared without `def` so it lives in the script binding and is
// visible in every stage and in post {} (values set in environment {} cannot be reliably
// reassigned from a stage).
RISK_LEVEL      = 'UNKNOWN'
APPROVAL_STATUS = 'NOT_REQUIRED'
DEPLOY_STATUS   = 'NOT_STARTED'
VERIFY_STATUS   = 'NOT_STARTED'
ROLLBACK_STATUS = 'NOT_REQUIRED'

def run(String cmd) {
    if (isUnix()) { sh cmd } else { bat cmd }
}

def runStatus(String cmd) {
    return isUnix() ? sh(script: cmd, returnStatus: true) : bat(script: cmd, returnStatus: true)
}

def runOutput(String cmd) {
    // On Windows, '@' stops bat from echoing the command into the captured output.
    return isUnix() ? sh(script: cmd, returnStdout: true).trim()
                    : bat(script: "@${cmd}", returnStdout: true).trim()
}

def py() {
    return isUnix() ? '.venv/bin/python' : '.venv\\Scripts\\python.exe'
}

pipeline {
    agent any

    options {
        disableConcurrentBuilds()
    }

    parameters {
        string(name: 'CHANGE_ID', defaultValue: '1', description: 'Framework change ID')
        string(name: 'APP_VERSION', defaultValue: 'v2', description: 'Target application version')
        choice(name: 'DEPLOY_ADAPTER', choices: ['local', 'artifact', 'iis'],
               description: 'Deployment target: version file, artifact directories, or IIS staging (Windows agent)')
    }

    environment {
        FRAMEWORK_URL  = 'http://127.0.0.1:8000'
        SAMPLE_APP_URL = 'http://127.0.0.1:9000'
        PYTHONUNBUFFERED = '1'
        // Secret-text credential holding a framework API key with the 'submitter' role
        // (create it with: python scripts/manage_keys.py create --name jenkins --role submitter).
        FRAMEWORK_API_KEY = credentials('bits-framework-submitter-key')
    }

    stages {
        stage('Setup') {
            steps {
                script {
                    // Parameters reach a shell, so only allow safe shapes.
                    if (!(params.CHANGE_ID ==~ /\d+/)) {
                        error("CHANGE_ID must be a positive integer, got '${params.CHANGE_ID}'")
                    }
                    if (!(params.APP_VERSION ==~ /[A-Za-z0-9._-]+/)) {
                        error("APP_VERSION may only contain letters, digits, '.', '_' and '-'")
                    }
                    // Workspace-local virtual environment; nothing is installed globally.
                    if (isUnix()) {
                        sh 'python3 -m venv .venv'
                    } else {
                        bat 'python -m venv .venv'
                    }
                    run("${py()} -m pip install --quiet --upgrade pip")
                    run("${py()} -m pip install --quiet -r requirements.txt -r requirements-dev.txt")
                }
            }
        }

        stage('Environment Checks') {
            // Lint and pre-checks only. Tests run in Risk-Based Validation, chosen by risk tier.
            steps {
                script {
                    run("${py()} --version")
                    run("${py()} -m ruff check .")
                    run("${py()} -m compileall -q app sample_app scripts tests")
                }
            }
        }

        stage('Retrieve Risk Policy') {
            steps {
                script {
                    RISK_LEVEL = runOutput(
                        "${py()} scripts/fwctl.py policy --change-id ${params.CHANGE_ID} --field risk_level"
                    )
                    def checks = runOutput(
                        "${py()} scripts/fwctl.py policy --change-id ${params.CHANGE_ID} --field required_checks"
                    )
                    echo "Risk level: ${RISK_LEVEL}"
                    echo "Required checks: ${checks}"
                }
            }
        }

        stage('Risk-Based Validation') {
            steps {
                script {
                    run("${py()} scripts/validate.py --change-id ${params.CHANGE_ID}")
                }
            }
        }

        stage('Manual Approval') {
            when {
                expression { return RISK_LEVEL == 'HIGH' }
            }
            steps {
                script {
                    APPROVAL_STATUS = 'PENDING'
                    def answer
                    timeout(time: 10, unit: 'MINUTES') {
                        answer = input(
                            message: "Approve HIGH-risk deployment of change ${params.CHANGE_ID}?",
                            ok: 'Submit decision',
                            submitterParameter: 'APPROVER',
                            parameters: [
                                choice(name: 'DECISION', choices: ['APPROVED', 'REJECTED'],
                                       description: 'Approval decision'),
                                text(name: 'JUSTIFICATION', defaultValue: '',
                                     description: 'Justification (required when rejecting)')
                            ]
                        )
                    }
                    // Approver identity and free text go through environment variables,
                    // never through shell interpolation.
                    // The approval is made with an 'approver'-role key; the framework records that
                    // key's name as the approver and the Jenkins user as on_behalf_of.
                    withCredentials([string(credentialsId: 'bits-framework-approver-key',
                                            variable: 'FRAMEWORK_API_KEY')]) {
                        withEnv(["APPROVAL_APPROVER=${answer.APPROVER}",
                                 "APPROVAL_JUSTIFICATION=${answer.JUSTIFICATION ?: ''}"]) {
                            run("${py()} scripts/fwctl.py approve --change-id ${params.CHANGE_ID} --decision ${answer.DECISION}")
                        }
                    }
                    APPROVAL_STATUS = answer.DECISION
                    if (answer.DECISION != 'APPROVED') {
                        error("Change ${params.CHANGE_ID} rejected by ${answer.APPROVER}")
                    }
                }
            }
        }

        stage('Gate Check') {
            // Every required check must have a latest PASSED result, and HIGH changes need
            // a latest APPROVED decision. Exit 3 means the gate is closed.
            steps {
                script {
                    def rc = runStatus("${py()} scripts/fwctl.py gate --change-id ${params.CHANGE_ID}")
                    if (rc != 0) {
                        DEPLOY_STATUS = 'BLOCKED'
                        error("Deployment gate closed for change ${params.CHANGE_ID}")
                    }
                }
            }
        }

        stage('Deployment') {
            steps {
                script {
                    DEPLOY_STATUS = 'IN_PROGRESS'
                    // deploy.py re-checks the gate, verifies /health and rolls back on failure.
                    // Exit codes: 0 ok, 1 verification failed + rollback ok,
                    //             2 rollback failed, 3 gate closed (nothing deployed).
                    def rc = runStatus(
                        "${py()} scripts/deploy.py deploy --adapter ${params.DEPLOY_ADAPTER} --change-id ${params.CHANGE_ID} --version ${params.APP_VERSION} --url ${env.SAMPLE_APP_URL}"
                    )
                    if (rc == 0) {
                        DEPLOY_STATUS = 'SUCCESS'
                    } else if (rc == 3) {
                        DEPLOY_STATUS = 'BLOCKED'
                        error('Deployment refused by the gate')
                    } else if (rc == 4) {
                        DEPLOY_STATUS = 'FAILED'
                        error('The deployment adapter could not apply the release (nothing switched)')
                    } else {
                        DEPLOY_STATUS = 'FAILED'
                        VERIFY_STATUS = 'FAILED'
                        ROLLBACK_STATUS = (rc == 1) ? 'SUCCESS' : 'FAILED'
                        error("Deployment failed (deploy.py exit ${rc}); rollback ${ROLLBACK_STATUS}")
                    }
                }
            }
        }

        stage('Post-Deployment Verification') {
            steps {
                script {
                    def rc = runStatus(
                        "${py()} scripts/deploy.py verify --adapter ${params.DEPLOY_ADAPTER} --version ${params.APP_VERSION} --url ${env.SAMPLE_APP_URL}"
                    )
                    if (rc == 0) {
                        VERIFY_STATUS = 'PASSED'
                    } else {
                        VERIFY_STATUS = 'FAILED'
                        def rb = runStatus("${py()} scripts/deploy.py rollback --adapter ${params.DEPLOY_ADAPTER} --url ${env.SAMPLE_APP_URL}")
                        ROLLBACK_STATUS = (rb == 0) ? 'SUCCESS' : 'FAILED'
                        error("Post-deployment verification failed; rollback ${ROLLBACK_STATUS}")
                    }
                }
            }
        }
    }

    post {
        always {
            script {
                if (DEPLOY_STATUS == 'IN_PROGRESS') {
                    // Interrupted while deploy.py was running: restore the previous version.
                    def rb = runStatus("${py()} scripts/deploy.py rollback --adapter ${params.DEPLOY_ADAPTER} --url ${env.SAMPLE_APP_URL}")
                    DEPLOY_STATUS = 'FAILED'
                    ROLLBACK_STATUS = (rb == 0) ? 'SUCCESS' : 'FAILED'
                }
                def result = currentBuild.currentResult
                def buildStatus = (result == 'SUCCESS') ? 'SUCCESS'
                                : (result == 'ABORTED') ? 'ABORTED'
                                : (result == 'UNSTABLE') ? 'UNSTABLE' : 'FAILED'
                if (APPROVAL_STATUS == 'PENDING') {
                    APPROVAL_STATUS = (result == 'ABORTED') ? 'REJECTED' : 'PENDING'
                }
                def rc = runStatus(
                    "${py()} scripts/fwctl.py record-pipeline --change-id ${params.CHANGE_ID}" +
                    " --build-status ${buildStatus} --approval-status ${APPROVAL_STATUS}" +
                    " --deployment-status ${DEPLOY_STATUS} --verification-status ${VERIFY_STATUS}" +
                    " --rollback-status ${ROLLBACK_STATUS}" +
                    " --duration-ms ${currentBuild.duration}" +
                    " --details \"Jenkins build ${env.BUILD_NUMBER}: ${result}\""
                )
                if (rc != 0) {
                    echo 'Warning: could not record the pipeline run in the framework API'
                }
            }
        }
    }
}
