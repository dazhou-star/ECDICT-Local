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
$LaunchUrlTemplate = "$EcdictBaseUrl/?taskmesh_task_id={taskId}&taskmesh_execution_id={executionId}&taskmesh_external_key={externalKey}"
$ProviderResponse = Invoke-WebRequest -Uri "$TaskMeshBaseUrl/api/providers" -Method Get
$ProviderRows = ConvertFrom-Json -InputObject $ProviderResponse.Content
$Provider = $null
foreach ($ProviderRow in $ProviderRows) {
    if ([string]::Equals([string]$ProviderRow.key, $ProviderKey, [System.StringComparison]::Ordinal)) {
        if ($null -ne $Provider) {
            throw "Multiple Providers found with key '$ProviderKey'."
        }
        $Provider = $ProviderRow
    }
}

if ($null -eq $Provider) {
    $CreateProvider = @{
        key = $ProviderKey; name = "ECDICT Write Vocabulary Review"; kind = "process"
        entryPoint = $ProviderScript; launchUrlTemplate = $LaunchUrlTemplate; executable = $PythonExecutable
        arguments = $Arguments; workingDirectory = $RepoRoot
        timeoutSeconds = 60; enabled = $true
    }
    $Provider = Invoke-RestMethod -Uri "$TaskMeshBaseUrl/api/providers" -Method Post -ContentType "application/json" -Body ($CreateProvider | ConvertTo-Json -Depth 8)
} else {
    $ExpectedArguments = [string[]]@($Arguments)
    $ActualArguments = [string[]]@($Provider.arguments)
    $ArgumentsMatch = $ActualArguments.Length -eq $ExpectedArguments.Length
    if ($ArgumentsMatch) {
        for ($ArgumentIndex = 0; $ArgumentIndex -lt $ExpectedArguments.Length; $ArgumentIndex++) {
            if (-not [string]::Equals($ActualArguments[$ArgumentIndex], $ExpectedArguments[$ArgumentIndex], [System.StringComparison]::Ordinal)) {
                $ArgumentsMatch = $false
                break
            }
        }
    }

    $ProviderMatches =
        [string]::Equals([string]$Provider.name, "ECDICT Write Vocabulary Review", [System.StringComparison]::Ordinal) -and
        [string]::Equals([string]$Provider.kind, "process", [System.StringComparison]::Ordinal) -and
        [string]::Equals([string]$Provider.entryPoint, $ProviderScript, [System.StringComparison]::OrdinalIgnoreCase) -and
        [string]::Equals([string]$Provider.launchUrlTemplate, $LaunchUrlTemplate, [System.StringComparison]::Ordinal) -and
        [string]::Equals([string]$Provider.executable, $PythonExecutable, [System.StringComparison]::OrdinalIgnoreCase) -and
        [string]::Equals([string]$Provider.workingDirectory, $RepoRoot, [System.StringComparison]::OrdinalIgnoreCase) -and
        $Provider.timeoutSeconds -eq 60 -and
        $Provider.enabled -eq $true -and
        $ArgumentsMatch

    if (-not $ProviderMatches) {
        Write-Host "Provider configuration differs from the expected configuration:"
        Write-Host "  Name: actual='$($Provider.name)' expected='ECDICT Write Vocabulary Review'"
        Write-Host "  Kind: actual='$($Provider.kind)' expected='process'"
        Write-Host "  EntryPoint: actual='$($Provider.entryPoint)' expected='$ProviderScript'"
        Write-Host "  LaunchUrlTemplate: actual='$($Provider.launchUrlTemplate)' expected='$LaunchUrlTemplate'"
        Write-Host "  Executable: actual='$($Provider.executable)' expected='$PythonExecutable'"
        Write-Host "  WorkingDirectory: actual='$($Provider.workingDirectory)' expected='$RepoRoot'"
        Write-Host "  TimeoutSeconds: actual='$($Provider.timeoutSeconds)' expected='60'"
        Write-Host "  Enabled: actual='$($Provider.enabled)' expected='True'"
        Write-Host "  Actual arguments: $($ActualArguments -join ' | ')"
        Write-Host "  Expected arguments: $($ExpectedArguments -join ' | ')"
    }

    if (-not $ProviderMatches) {
        $UpdateProvider = @{
            name = "ECDICT Write Vocabulary Review"; kind = "process"
            entryPoint = $ProviderScript; launchUrlTemplate = $LaunchUrlTemplate; executable = $PythonExecutable
            arguments = $Arguments; workingDirectory = $RepoRoot
            timeoutSeconds = 60; enabled = $true
        }
        $Provider = Invoke-RestMethod -Uri "$TaskMeshBaseUrl/api/providers/$($Provider.id)" -Method Put -ContentType "application/json" -Body ($UpdateProvider | ConvertTo-Json -Depth 8)
    } else {
        Write-Host "Existing Provider configuration is correct; skipping update."
    }
}

$DefinitionResponse = Invoke-WebRequest -Uri "$TaskMeshBaseUrl/api/task-definitions" -Method Get
$Definitions = @(ConvertFrom-Json -InputObject $DefinitionResponse.Content | ForEach-Object { $_ })
$MatchingDefinitions = @()
foreach ($DefinitionRow in $Definitions) {
    if (
        [string]::Equals([string]$DefinitionRow.providerId, [string]$Provider.id, [System.StringComparison]::OrdinalIgnoreCase) -and
        [string]::Equals([string]$DefinitionRow.externalKey, $DefinitionExternalKey, [System.StringComparison]::Ordinal)
    ) {
        $MatchingDefinitions += $DefinitionRow
    }
}
if ($MatchingDefinitions.Count -gt 1) {
    $MatchingIds = ($MatchingDefinitions | ForEach-Object { [string]$_.id }) -join ", "
    throw "Multiple TaskDefinitions found for Provider '$ProviderKey' and external key '$DefinitionExternalKey': $MatchingIds"
}
$Definition = if ($MatchingDefinitions.Count -eq 1) { $MatchingDefinitions[0] } else { $null }
if ($null -eq $Definition) {
    $CreateDefinition = @{
        providerId = $Provider.id; externalKey = $DefinitionExternalKey
        name = "ECDICT Write Vocabulary Review Plan"
        description = "Daily import of upcoming Sunday-to-Friday review tasks from the ECDICT write vocabulary book."
        executionType = "user"; executionConfigJson = "{}"; executionPolicyJson = "{}"
        triggerType = "interval"; intervalSeconds = 86400; enabled = $true
    }
    $Definition = Invoke-RestMethod -Uri "$TaskMeshBaseUrl/api/task-definitions" -Method Post -ContentType "application/json" -Body ($CreateDefinition | ConvertTo-Json -Depth 8)
} elseif (-not $Definition.enabled -or $Definition.triggerType -ne "interval") {
    $UpdateDefinition = @{
        id = $Definition.id; providerId = $Provider.id; externalKey = $DefinitionExternalKey
        name = "ECDICT Write Vocabulary Review Plan"
        description = "Daily import of upcoming Sunday-to-Friday review tasks from the ECDICT write vocabulary book."
        executionType = "user"; executionConfigJson = "{}"; executionPolicyJson = "{}"
        triggerType = "interval"; intervalSeconds = 86400; enabled = $true
    }
    $Definition = Invoke-RestMethod -Uri "$TaskMeshBaseUrl/api/task-definitions/$($Definition.id)" -Method Put -ContentType "application/json" -Body ($UpdateDefinition | ConvertTo-Json -Depth 8)
}

$WriteVerificationRule = @{
    type = "json_conditions"
    conditions = @(
        @{ path = "$.protocol"; operator = "equals"; value = "ecdict-taskmesh-write-review-v1" }
        @{ path = "$.expectedWordCount"; operator = "greater_than"; value = 0 }
        @{ path = "$.completedWordCount"; operator = "equals_path"; valuePath = "$.expectedWordCount" }
        @{ path = "$.persisted"; operator = "equals"; value = $true }
        @{ path = "$.reviewDate"; operator = "equals_task_date" }
    )
}
$DefinitionId = ([string]$Definition.id).Trim()
$ParsedDefinitionId = [guid]::Empty
if (-not [guid]::TryParse($DefinitionId, [ref]$ParsedDefinitionId)) {
    throw "TaskMesh TaskDefinition lookup returned an invalid id: '$DefinitionId'."
}
$DefinitionUri = "$TaskMeshBaseUrl/api/task-definitions/$DefinitionId"
try {
    Invoke-RestMethod -Uri $DefinitionUri -Method Get | Out-Null
} catch {
    $Detail = $_.Exception.Message
    if ($null -ne $_.Exception.Response) {
        try {
            $Reader = New-Object System.IO.StreamReader($_.Exception.Response.GetResponseStream())
            $ResponseBody = $Reader.ReadToEnd()
            $Reader.Dispose()
            if ($ResponseBody) { $Detail += " Response: $ResponseBody" }
        } catch {}
    }
    throw "TaskMesh cannot find TaskDefinition '$DefinitionId': GET $DefinitionUri failed. Check that the registered definition exists in the database used by the running TaskMesh service. $Detail"
}
$VerificationUri = "$DefinitionUri/verification-rule"
$VerificationRule = @{ verificationRuleJson = ($WriteVerificationRule | ConvertTo-Json -Depth 10 -Compress) }
try {
    Invoke-RestMethod -Uri $VerificationUri -Method Put -ContentType "application/json" -Body ($VerificationRule | ConvertTo-Json -Depth 5) | Out-Null
} catch {
    $Detail = $_.Exception.Message
    if ($null -ne $_.Exception.Response) {
        try {
            $Reader = New-Object System.IO.StreamReader($_.Exception.Response.GetResponseStream())
            $ResponseBody = $Reader.ReadToEnd()
            $Reader.Dispose()
            if ($ResponseBody) { $Detail += " Response: $ResponseBody" }
        } catch {}
    }
    throw "TaskMesh rejected the generic verification-rule update: PUT $VerificationUri failed. If the preceding GET succeeded but this returned 404, the running TaskMesh service is likely outdated and must be restarted with the current build. $Detail"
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
