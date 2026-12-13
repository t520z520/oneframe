$ProgressPreference = "SilentlyContinue"
# The WSL VM shares a Windows GPU accounting domain. Read time, not an FPS estimate.
$ErrorActionPreference = 'Stop'
$vm = @(Get-Process -Name vmwp)
if ($vm.Count -ne 1) { throw 'Expected exactly one VM worker' }
$prefix = "pid_$($vm[0].Id)_"
$category = [Diagnostics.PerformanceCounterCategory]::new('GPU Engine')
while ($null -ne [Console]::ReadLine()) {
    $out = @{}
    $samples = $category.ReadCategory()['Utilization Percentage'].Values
    foreach ($s in $samples) {
        if ($s.InstanceName.StartsWith($prefix) -and $s.InstanceName.EndsWith('_engtype_3D')) {
            if ($s.Sample.CounterType -ne 'Timer100Ns') { throw 'Unexpected counter units' }
            $out[$s.InstanceName.Substring($prefix.Length)] = @($s.RawValue, $s.Sample.TimeStamp100nSec)
        }
    }
    [Console]::WriteLine((ConvertTo-Json -Compress -InputObject $out))
}
