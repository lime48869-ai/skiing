#Requires -Version 7.0
[CmdletBinding()]
param(
  [Parameter(Mandatory)][string]$InputFile,
  [Parameter(Mandatory)][string]$OutputFile,
  [int]$ShortSide = 1536,
  [int]$LongSide = 2048
)
# Only resample a finished photograph. Never crop, stretch, or overwrite it.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
if ($ShortSide -le 1080 -or $LongSide -le 1920) { throw 'Use a short side >1080 and long side >1920.' }
$source = (Resolve-Path -LiteralPath $InputFile).Path
$target = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputFile)
if ([IO.Path]::GetExtension($target) -ne '.png') { throw 'Use a PNG output path.' }
if (Test-Path -LiteralPath $target) { throw 'Output exists. Pick a new version.' }
$im = [Drawing.Image]::FromFile($source)
try {
  $w = $im.Width
  $h = $im.Height
  $ratio = [math]::Max(1.0,[math]::Max($ShortSide/[math]::Min($w,$h), $LongSide/[math]::Max($w,$h)))
  $outW = [int][math]::Round($w*$ratio)
  $outH = [int][math]::Round($h*$ratio)
  $dst = [Drawing.Bitmap]::new($outW,$outH,[Drawing.Imaging.PixelFormat]::Format24bppRgb)
  try {
    $g = [Drawing.Graphics]::FromImage($dst)
    $a = [Drawing.Imaging.ImageAttributes]::new()
    try {
      $a.SetWrapMode([Drawing.Drawing2D.WrapMode]::TileFlipXY)
      $g.InterpolationMode = 'HighQualityBicubic'
      $g.PixelOffsetMode = 'HighQuality'
      $g.DrawImage($im,[Drawing.Rectangle]::new(0,0,$outW,$outH),0,0,$w,$h,[Drawing.GraphicsUnit]::Pixel,$a)
    } finally { $a.Dispose(); $g.Dispose() }
    $file = [IO.File]::Open($target,[IO.FileMode]::CreateNew)
    try { $dst.Save($file,[Drawing.Imaging.ImageFormat]::Png) } finally { $file.Dispose() }
  } finally { $dst.Dispose() }
} finally { $im.Dispose() }
$check = [Drawing.Bitmap]::FromFile($target)
try {
  if ($check.Width -ne $outW -or $check.Height -ne $outH) { throw 'Readback mismatch' }
  $null = $check.GetPixel($outW-1,$outH-1)
  [pscustomobject]@{Rendered="$w×$h"; Delivered="$outW×$outH"; Resampled=($ratio -gt 1); SHA256=(Get-FileHash -LiteralPath $target).Hash}
} finally { $check.Dispose() }
