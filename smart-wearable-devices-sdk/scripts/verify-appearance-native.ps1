param(
  [string]$Project = (Join-Path $PSScriptRoot '../dist/build/mp-weixin'),
  [string]$DevTools = 'C:/Program Files (x86)/Tencent/微信web开发者工具/wechatide.cmd'
)
$ErrorActionPreference = 'Stop'
$Project = [IO.Path]::GetFullPath($Project)
$workspace = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$argumentsFile = Join-Path $workspace '.tmp-v13-native-arguments.json'
$checks = [Collections.Generic.List[string]]::new()

function Invoke-Native([string]$Name, [string[]]$Options) {
  $output = (& $DevTools -c Codex $Name --project $Project @Options | Out-String)
  $offset = $output.IndexOf('{')
  if ($offset -lt 0) { throw "${Name}: no structured result" }
  $response = $output.Substring($offset) | ConvertFrom-Json
  if (!$response.ok) { throw "${Name}: $($response.message)" }
  if ($response.result.success -eq $false) { throw "${Name}: native operation failed" }
  return $response.result
}
function Write-Arguments([object[]]$Values) {
  ConvertTo-Json -InputObject $Values -Depth 8 -Compress | Set-Content -LiteralPath $argumentsFile -Encoding utf8
}
function Read-Preference {
  Write-Arguments @('qkeer:appearance-template:v1')
  return (Invoke-Native 'automation_wx_api' @('--action','call','--method','getStorageSync','--args-file',$argumentsFile)).result
}
function Navigate([string]$Action, [string]$Url) {
  Invoke-Native 'automation_navigate' @('--action',$Action,'--url',$Url) | Out-Null
}
function Tap([string]$Selector) {
  Invoke-Native 'automation_element_action' @('--action','tap','--selector',$Selector,'--wait-for-selector',$Selector) | Out-Null
}
function Evaluate([string]$Source, [object[]]$Values) {
  Write-Arguments $Values
  $result = Invoke-Native 'automation_evaluate' @('--fn-source',$Source,'--args-file',$argumentsFile)
  for ($depth = 0; $depth -lt 4; $depth++) {
    if ($null -eq $result.result) { break }
    $result = $result.result
  }
  return $result
}
function Emit-Component([string]$Selector, [string]$Event) {
  Evaluate 'function(selector,event){var c=getCurrentPages().pop().selectComponent(selector);if(!c)throw Error();c.$vm.$emit(event);return true;}' @($Selector,$Event) | Out-Null
}
function Wait-Component([string]$Selector) {
  Invoke-Native 'automation_page_action' @('--action','querySelector','--selector',$Selector,'--wait-for-selector',$Selector) | Out-Null
}

try {
  Invoke-Native 'automation_wx_api' @('--action','mock','--method','openBluetoothAdapter','--function-declaration','function(options){var error={errCode:10001};if(options.fail)options.fail(error);if(options.complete)options.complete(error);}') | Out-Null
  Invoke-Native 'automation_wx_api' @('--action','mock','--method','showModal','--function-declaration','function(options){if(options.success)options.success({confirm:false,cancel:true});if(options.complete)options.complete({confirm:false,cancel:true});}') | Out-Null
  Navigate 'reLaunch' '/pages/mine/mine'
  Navigate 'navigateTo' '/pagesA/mines/appearance'
  Tap '#appearance-v13'
  Tap '.appearance-save'
  if ((Read-Preference) -ne 'v13') { throw 'V13 preference did not persist' }
  $checks.Add('native-v13-save')

  Navigate 'navigateTo' '/homeDetail/sleepPage/sleepPage?selectedDate=2026-10-24'
  Wait-Component '#v13-sleep-record'
  $date = Evaluate 'function(selector){var c=getCurrentPages().pop().selectComponent(selector);return c.$vm.$props.date;}' @('#v13-sleep-record')
  if ($date -ne '2026-10-24') { throw 'Sleep detail lost the selected date' }
  $checks.Add('native-historical-date')
  Emit-Component '#v13-sleep-record' 'review'
  Wait-Component '#v13-body'
  $reviewDate = Evaluate 'function(bodySelector,reviewSelector){var body=getCurrentPages().pop().selectComponent(bodySelector);var review=body.selectComponent(reviewSelector);return review.$vm.$props.date;}' @('#v13-body','#v13-review')
  if ($reviewDate -ne '2026-10-24') { throw 'Review handoff lost the selected date' }
  $checks.Add('native-review-handoff')
  Emit-Component '#v13-body' 'report'
  Wait-Component '#v13-habit-report'
  Emit-Component '#v13-habit-report' 'back'
  Wait-Component '#v13-body'
  $returnedDate = Evaluate 'function(bodySelector,reviewSelector){var body=getCurrentPages().pop().selectComponent(bodySelector);return body.selectComponent(reviewSelector).$vm.$props.date;}' @('#v13-body','#v13-review')
  if ($returnedDate -ne '2026-10-24') { throw 'Report return lost the body date or trends mode' }
  $checks.Add('native-habit-report-return')

  Evaluate 'function(selector){var component=getCurrentPages().pop().selectComponent(selector);component.$vm.$.exposed.openCalendar();return true;}' @('#v13-body') | Out-Null
  Invoke-Native 'simulator_screenshot' @('--path',(Join-Path $workspace '.tmp-v13-native-calendar-open.jpg')) | Out-Null
  Navigate 'switchTab' '/pages/mine/mine'
  Navigate 'switchTab' '/pages/health/health'
  Wait-Component '#v13-body'
  Invoke-Native 'simulator_screenshot' @('--path',(Join-Path $workspace '.tmp-v13-native-calendar-return.jpg')) | Out-Null
  $checks.Add('native-calendar-open-and-return-captured')

  Evaluate 'function(url){wx.navigateTo({url:url});return true;}' @('/homeDetail/exercise/exercise?selectedDate=2026-10-24&selectedDayIndex=3') | Out-Null
  Wait-Component '#v13-activity'
  $activityDate = Evaluate 'function(selector){return getCurrentPages().pop().selectComponent(selector).$vm.$props.date;}' @('#v13-activity')
  if ($activityDate -ne '2026-10-24') { throw 'Activity detail lost the selected date' }
  $checks.Add('native-activity-layout')
  Navigate 'switchTab' '/pages/mine/mine'
  Navigate 'navigateTo' '/pagesA/mines/appearance'
  Tap '#appearance-classic'
  Tap '.appearance-save'
  if ((Read-Preference) -ne 'classic') { throw 'Classic rollback did not persist' }
  Wait-Component '.menu-section'
  $checks.Add('native-classic-rollback')
  Navigate 'navigateTo' '/pagesA/mines/appearance'
  Tap '#appearance-v13'
  Tap '.appearance-save'
  if ((Read-Preference) -ne 'v13') { throw 'V13 final selection did not persist' }
  Wait-Component '#v13-mine'
  $checks.Add('native-v13-final-selection')
  Navigate 'reLaunch' '/pages/awareness/awareness'
  Wait-Component '#v13-today'
  $checks.Add('native-v13-relaunch')
  @{ status='passed'; checks=$checks.ToArray(); note='Local simulator; no credential edits, health-record write calls or release. Native component events supplement browser pointer tests.' } | ConvertTo-Json -Depth 5 | Set-Content (Join-Path $workspace 'docs/qa/v13-appearance/native-checks.json') -Encoding utf8
  Write-Output ('Native V13 checks passed: ' + ($checks -join ', '))
} finally {
  Invoke-Native 'automation_wx_api' @('--action','restore','--method','showModal') | Out-Null
  Invoke-Native 'automation_wx_api' @('--action','restore','--method','openBluetoothAdapter') | Out-Null
}
