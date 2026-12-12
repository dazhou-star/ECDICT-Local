param(
    [string]$TaskMeshBaseUrl = "http://127.0.0.1:5080",
    [string]$EcdictBaseUrl = "http://127.0.0.1:8000",
    [string]$PythonExecutable = "python"
)
$ErrorActionPreference = "Stop"
$TaskMeshBaseUrl = $TaskMeshBaseUrl.TrimEnd("/")
$EcdictBaseUrl = $EcdictBaseUrl.TrimEnd("/")
$RepoRoot = Split-Path -Parent $PSScriptRoot
$ProviderScript = Join-Path $PSScriptRoot "taskmesh_provider.py"
if (-not (Test-Path $ProviderScript)) { throw "Provider script not found: $ProviderScript" }

Invoke-RestMethod -Uri "$TaskMeshBaseUrl/api/health/database" -Method Get | Out-Null
Invoke-RestMethod -Uri "$EcdictBaseUrl/api/health" -Method Get | Out-Null

$ProviderKey = "ecdict-write-review"
$DefinitionExternalKey = "ecdict-write-review-v1"
$Arguments = @($ProviderScript, "--base-url", $EcdictBaseUrl)
$Providers = @(Invoke-RestMethod -Uri "$TaskMeshBaseUrl/api/providers" -Method Get)
$Provider = $Providers | Where-Object { $_.key -eq $ProviderKey } | Select-Object -First 1

if ($null -eq $Provider) {
    $CreateProvider = @{
        key = $ProviderKey; name = "ECDICT 写单词复习"; kind = "process"
        entryPoint = $ProviderScript; executable = $PythonExecutable
        arguments = $Arguments; workingDirectory = $RepoRoot
        timeoutSeconds = 60; enabled = $true
    }
    $Provider = Invoke-RestMethod -Uri "$TaskMeshBaseUrl/api/providers" -Method Post -ContentType "application/json" -Body ($CreateProvider | ConvertTo-Json -Depth 8)
} else {
    $UpdateProvider = @{
        name = "ECDICT 写单词复习"; kind = "process"
        entryPoint = $ProviderScript; executable = $PythonExecutable
        arguments = $Arguments; workingDirectory = $RepoRoot
        timeoutSeconds = 60; enabled = $true
    }
    $Provider = Invoke-RestMethod -Uri "$TaskMeshBaseUrl/api/providers/$($Provider.id)" -Method Put -ContentType "application/json" -Body ($UpdateProvider | ConvertTo-Json -Depth 8)
}

$Definitions = @(Invoke-RestMethod -Uri "$TaskMeshBaseUrl/api/task-definitions" -Method Get)
$Definition = $Definitions | Where-Object {
    $_.providerId -eq $Provider.id -and $_.externalKey -eq $DefinitionExternalKey
} | Select-Object -First 1
if ($null -eq $Definition) {
    $CreateDefinition = @{
        providerId = $Provider.id; externalKey = $DefinitionExternalKey
        name = "ECDICT 写单词复习计划"
        description = "每天从 ECDICT 写单词本读取未来周日到周五的复习计划。"
        executionType = "user"; executionConfigJson = "{}"; executionPolicyJson = "{}"
        triggerType = "interval"; intervalSeconds = 86400; enabled = $true
    }
    $Definition = Invoke-RestMethod -Uri "$TaskMeshBaseUrl/api/task-definitions" -Method Post -ContentType "application/json" -Body ($CreateDefinition | ConvertTo-Json -Depth 8)
} elseif (-not $Definition.enabled -or $Definition.triggerType -ne "interval") {
    $UpdateDefinition = @{
        id = $Definition.id; providerId = $Provider.id; externalKey = $DefinitionExternalKey
        name = "ECDICT 写单词复习计划"
        description = "每天从 ECDICT 写单词本读取未来周日到周五的复习计划。"
        executionType = "user"; executionConfigJson = "{}"; executionPolicyJson = "{}"
        triggerType = "interval"; intervalSeconds = 86400; enabled = $true
    }
    $Definition = Invoke-RestMethod -Uri "$TaskMeshBaseUrl/api/task-definitions/$($Definition.id)" -Method Put -ContentType "application/json" -Body ($UpdateDefinition | ConvertTo-Json -Depth 8)
}

$RunUri = "$TaskMeshBaseUrl/api/providers/$($Provider.id)/runs?taskDefinitionId=$($Definition.id)"
$RunResult = Invoke-RestMethod -Uri $RunUri -Method Post
if ($RunResult.run.status -ne "succeeded") { throw "ECDICT Provider process failed: $($RunResult.run.error)" }
if ($RunResult.importError) { throw "Provider output could not be imported: $($RunResult.importError)" }
$Import = $RunResult.taskImport
Write-Host "ECDICT Provider registered and executed."
Write-Host "Provider: $($Provider.id)"
Write-Host "Task Definition: $($Definition.id)"
Write-Host "Received: $($Import.receivedCount); created: $($Import.createdCount); updated: $($Import.updatedCount); skipped: $($Import.skippedCount)"
Write-Host "The definition will refresh every 24 hours. ECDICT review state was not modified."
