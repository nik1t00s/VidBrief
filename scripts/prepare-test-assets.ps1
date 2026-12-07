$ErrorActionPreference = 'Stop'
$projectRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$verification = Join-Path $projectRoot '.verification'
New-Item -ItemType Directory -Force -Path $verification | Out-Null
$voice = New-Object -ComObject SAPI.SpVoice
$stream = New-Object -ComObject SAPI.SpFileStream
try {
    $stream.Open((Join-Path $verification 'speech.wav'),3,$false)
    $voice.AudioOutputStream = $stream
    $voice.Rate = -1
    $voice.Speak('Today we are testing a video application. The meeting starts at nine in the morning. Our team will prepare a clear summary and translate the important ideas.') | Out-Null
} finally { $stream.Close() }
# Isolated test cache, not the user's Whisper cache.
$savedEnvironment = @{}
foreach ($key in @('VIDBRIEF_MODEL_CACHE','HF_HOME','HF_HUB_DISABLE_XET')) { $savedEnvironment[$key] = [Environment]::GetEnvironmentVariable($key) }
$env:VIDBRIEF_MODEL_CACHE = Join-Path $verification 'models'
$env:HF_HOME = Join-Path $verification 'huggingface'
$env:HF_HUB_DISABLE_XET = '1'
Push-Location $projectRoot
try {
    & '.\.build-env\Scripts\python.exe' -c "from pathlib import Path; from vidbrief.transcriber import transcribe; result=transcribe(Path('.verification/speech.wav'),model_size='tiny',language='en'); print(result.as_timestamped_text()); assert len(result.text)>30"
    if ($LASTEXITCODE -ne 0) { throw 'Test speech/model preparation failed' }
} finally {
    Pop-Location
    foreach ($key in $savedEnvironment.Keys) { [Environment]::SetEnvironmentVariable($key,$savedEnvironment[$key]) }
}
