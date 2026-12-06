$ErrorActionPreference = "Stop"

$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$sourcePath = Join-Path $projectRoot "config\system.json"
$targetPath = Join-Path $projectRoot "packaging\system.json"

if (-not (Test-Path $sourcePath)) {
    throw "Runtime config was not found: $sourcePath"
}

$config = Get-Content -LiteralPath $sourcePath -Raw -Encoding UTF8 | ConvertFrom-Json

# Never transfer installation-machine credentials, endpoints, or local model paths.
$secretFields = @(
    "operator_token",
    "push_webhook",
    "wechat_app_id",
    "wechat_app_secret",
    "wechat_template_id_trap",
    "wechat_template_id_door_block",
    "custom_tts_endpoint",
    "custom_tts_api_key",
    "custom_tts_voice_id",
    "ai_vision_model_path",
    "cors_origins"
)
foreach ($field in $secretFields) {
    if ($config.PSObject.Properties.Name -contains $field) {
        $config.$field = ""
    }
}

$config.db_path = "./data/elevator.db"
$config.log_path = "./logs"
$config.wechat_enabled = $false
$config.wechat_validation_status = "never"
$config.wechat_validation_error = ""
$config.wechat_validated_at = ""
$config.push_enabled = $false
$config.tts_enabled = $false
$config.ai_vision_enabled = $false
$config.auth_enabled = $true
$config.voice_preset_messages = @{}
$config.created_at = (Get-Date).ToString("o")
$config.updated_at = (Get-Date).ToString("o")

$json = $config | ConvertTo-Json -Depth 8
Set-Content -LiteralPath $targetPath -Value $json -Encoding UTF8
Write-Output "[OK] Release configuration prepared: $targetPath"
