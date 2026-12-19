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

# Validate the exact export route before creating or changing anything in TaskMesh.
$ReadExportUri = "$EcdictBaseUrl/api/integrations/taskmesh/read-vocabulary"
try {
    $ReadExport = Invoke-RestMethod -Uri $ReadExportUri -Method Get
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
    throw "ECDICT read-vocabulary export is unavailable: GET $ReadExportUri failed. The running ECDICT server likely has not loaded the read integration route. Pull the latest feature/word-mastery-read branch and restart the process listening on port 8000. Details: $Detail"
}
if ($ReadExport.protocol_version -ne 2 -or $ReadExport.provider -ne "ecdict-read-vocabulary" -or $ReadExport.tasks -isnot [array]) {
    throw "ECDICT endpoint $ReadExportUri responded, but its payload is not a valid read-vocabulary Provider export (expected protocol_version=2, provider=ecdict-read-vocabulary, tasks=array)."
}
Write-Host "ECDICT read export verified: $($ReadExport.tasks.Count) dated task(s)."

$ProviderKey = "ecdict-read-vocabulary"
$DefinitionExternalKey = "ecdict-read-vocabulary-v1"
$Arguments = @($ProviderScript, "--base-url", $EcdictBaseUrl, "--book", "read")
$LaunchUrlTemplate = "$EcdictBaseUrl/?taskmesh_task_id={taskId}&taskmesh_execution_id={executionId}&taskmesh_external_key={externalKey}"
$ProviderResponse = Invoke-WebRequest -Uri "$TaskMeshBaseUrl/api/providers" -Method Get
$ProviderRows = @(ConvertFrom-Json -InputObject $ProviderResponse.Content | ForEach-Object { $_ })
$MatchingProviders = @()
foreach ($ProviderRow in $ProviderRows) {
    if ([string]::Equals([string]$ProviderRow.key, $ProviderKey, [System.StringComparison]::Ordinal)) {
        $MatchingProviders += $ProviderRow
    }
}
if ($MatchingProviders.Count -gt 1) {
    throw "Multiple Providers found with key '$ProviderKey'."
}
$Provider = if ($MatchingProviders.Count -eq 1) { $MatchingProviders[0] } else { $null }

if ($null -eq $Provider) {
    $CreateProvider = @{
        key = $ProviderKey; name = "ECDICT Read Vocabulary"; kind = "process"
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
        [string]::Equals([string]$Provider.name, "ECDICT Read Vocabulary", [System.StringComparison]::Ordinal) -and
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
        Write-Host "  Name: actual='$($Provider.name)' expected='ECDICT Read Vocabulary'"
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
            name = "ECDICT Read Vocabulary"; kind = "process"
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
        name = "ECDICT Read Vocabulary Plan"
        description = "Daily import of date-grouped reading tasks from the ECDICT read vocabulary book."
        executionType = "user"; executionConfigJson = "{}"; executionPolicyJson = "{}"
        triggerType = "interval"; intervalSeconds = 86400; enabled = $true
    }
    $Definition = Invoke-RestMethod -Uri "$TaskMeshBaseUrl/api/task-definitions" -Method Post -ContentType "application/json" -Body ($CreateDefinition | ConvertTo-Json -Depth 8)
} elseif (-not $Definition.enabled -or $Definition.triggerType -ne "interval") {
    $UpdateDefinition = @{
        id = $Definition.id; providerId = $Provider.id; externalKey = $DefinitionExternalKey
        name = "ECDICT Read Vocabulary Plan"
        description = "Daily import of date-grouped reading tasks from the ECDICT read vocabulary book."
        executionType = "user"; executionConfigJson = "{}"; executionPolicyJson = "{}"
        triggerType = "interval"; intervalSeconds = 86400; enabled = $true
    }
    $Definition = Invoke-RestMethod -Uri "$TaskMeshBaseUrl/api/task-definitions/$($Definition.id)" -Method Put -ContentType "application/json" -Body ($UpdateDefinition | ConvertTo-Json -Depth 8)
}

$ProviderId = ([string]$Provider.id).Trim()
$DefinitionId = ([string]$Definition.id).Trim()
$ParsedProviderId = [guid]::Empty
$ParsedDefinitionId = [guid]::Empty
if (-not [guid]::TryParse($ProviderId, [ref]$ParsedProviderId)) {
    throw "TaskMesh Provider returned an invalid id: '$ProviderId'"
}
if (-not [guid]::TryParse($DefinitionId, [ref]$ParsedDefinitionId)) {
    throw "TaskMesh TaskDefinition lookup returned an invalid id: '$DefinitionId'. Refusing to send a malformed Provider run request."
}
$ReadVerificationRule = @{
    type = "json_conditions"
    conditions = @(
        @{ path = "$.protocol"; operator = "equals"; value = "ecdict-taskmesh-read-review-v1" }
        @{ path = "$.expectedSenseCount"; operator = "greater_than"; value = 0 }
        @{ path = "$.completedSenseCount"; operator = "equals_path"; valuePath = "$.expectedSenseCount" }
        @{ path = "$.persisted"; operator = "equals"; value = $true }
        @{ path = "$.masteryManagedBy"; operator = "equals"; value = "ECDICT" }
        @{ path = "$.reviewDate"; operator = "equals_task_date" }
    )
}
$VerificationRuleRequest = @{
    verificationRuleJson = ($ReadVerificationRule | ConvertTo-Json -Depth 10 -Compress)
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
try {
    Invoke-RestMethod -Uri $VerificationUri -Method Put -ContentType "application/json" -Body ($VerificationRuleRequest | ConvertTo-Json -Depth 5) | Out-Null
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
Write-Host "Configured TaskMesh automatic verification from the ECDICT Read result contract."

$RunUri = "$TaskMeshBaseUrl/api/providers/$ProviderId/runs?taskDefinitionId=$([uri]::EscapeDataString($DefinitionId))"
try {
    $RunResult = Invoke-RestMethod -Uri $RunUri -Method Post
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
    throw "TaskMesh rejected Provider run: POST $RunUri failed. $Detail"
}
if ($RunResult.run.status -ne "succeeded") { throw "ECDICT Provider process failed: $($RunResult.run.error)" }
if ($RunResult.importError) { throw "Provider output could not be imported: $($RunResult.importError)" }
$Import = $RunResult.taskImport
Write-Host "ECDICT Provider registered and executed."
Write-Host "Provider: $($Provider.id)"
Write-Host "Task Definition: $($Definition.id)"
Write-Host "Received: $($Import.receivedCount); created: $($Import.createdCount); updated: $($Import.updatedCount); skipped: $($Import.skippedCount)"
Write-Host "The definition will refresh every 24 hours. TaskMesh verifies the persisted result using configured JSON conditions."
