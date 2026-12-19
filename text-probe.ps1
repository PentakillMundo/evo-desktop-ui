[CmdletBinding()]
param(
    [ValidateRange(1, 2147483647)][int]$ChatGptPid,
    [ValidateRange(1, 900)][int]$Seconds = 30,
    [ValidateSet('foreground', 'covered', 'minimized', 'other-desktop', 'unspecified')]
    [string]$Context = 'unspecified',
    [string]$StopName = 'Stop generating',
    [string]$StopAutomationId,
    [switch]$InspectComposer,
    [switch]$Heartbeat
)
$ErrorActionPreference = 'Stop'
function Write-State($state, $reason, $match = $null) {
    [ordered]@{
        text = $state
        reason = $reason
        match = $match
        context = $Context
        time = [DateTimeOffset]::UtcNow.ToString('o')
    } | ConvertTo-Json -Compress
}
$supportedProcesses = @('ChatGPT', 'chrome', 'msedge', 'firefox', 'CodexBrowser')
$scanWindows = ($Heartbeat -or $InspectComposer) -and -not $ChatGptPid
if (-not $ChatGptPid -and -not $scanWindows) {
    $targets = @(Get-Process -Name ChatGPT -ErrorAction SilentlyContinue | Where-Object MainWindowHandle)
    $main = @($targets | Where-Object MainWindowTitle -eq 'ChatGPT')
    if ($main.Count -eq 1) { $targets = $main }
    if ($targets.Count -ne 1) { Write-State 'unavailable' 'Supply the PID of the ChatGPT.exe window'; exit 2 }
    $ChatGptPid = $targets[0].Id
}
if (-not $scanWindows) {
    $target = Get-Process -Id $ChatGptPid -ErrorAction SilentlyContinue
    if (-not $target -or $target.ProcessName -notin $supportedProcesses) {
        Write-State 'unavailable' 'Target must be ChatGPT or a supported browser'
        exit 2
    }
}
try {
    Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, WindowsBase
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class ChatGptWindow {
    [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr handle);
    [StructLayout(LayoutKind.Sequential)] public struct Point { public int X; public int Y; }
    [DllImport("user32.dll")] public static extern bool GetPhysicalCursorPos(out Point point);
    [DllImport("user32.dll")] public static extern IntPtr WindowFromPhysicalPoint(Point point);
    [DllImport("user32.dll")] public static extern IntPtr GetAncestor(IntPtr handle, uint flags);
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr handle, out uint processId);
    private delegate bool WindowCallback(IntPtr handle, IntPtr data);
    [DllImport("user32.dll")] private static extern bool EnumWindows(WindowCallback callback, IntPtr data);
    [DllImport("user32.dll")] private static extern bool IsWindowVisible(IntPtr handle);
    public static IntPtr[] VisibleWindows(uint processId) {
        var windows = new System.Collections.Generic.List<IntPtr>();
        EnumWindows(delegate(IntPtr handle, IntPtr data) {
            uint owner;
            GetWindowThreadProcessId(handle, out owner);
            if (owner == processId && IsWindowVisible(handle)) windows.Add(handle);
            return true;
        }, IntPtr.Zero);
        return windows.ToArray();
    }
    [ComImport, Guid("A5CD92FF-29BE-454C-8D04-D82879FB3F1B"),
        InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IViewDesktop {
        void IsWindowOnCurrentVirtualDesktop(IntPtr handle, [MarshalAs(UnmanagedType.Bool)] out bool current);
    }
    public static bool IsCurrent(IntPtr handle) {
        var manager = Activator.CreateInstance(Type.GetTypeFromCLSID(
            new Guid("AA509086-5CA9-4C25-8F95-589D3C07B48A")));
        try { bool current; ((IViewDesktop)manager).IsWindowOnCurrentVirtualDesktop(handle, out current); return current; }
        finally { Marshal.ReleaseComObject(manager); }
    }
}
'@
    $button = [Windows.Automation.PropertyCondition]::new(
        [Windows.Automation.AutomationElement]::ControlTypeProperty, [Windows.Automation.ControlType]::Button)
    $stopNames = if ($PSBoundParameters.ContainsKey('StopName')) { @($StopName) } else {
        @('Stop generating', 'Stop generating response', 'Stop response', 'Stop streaming')
    }
    $stopId = if ($StopAutomationId) { $StopAutomationId } else { 'stop-button' }
    $identities = foreach ($name in $stopNames) {
        [Windows.Automation.PropertyCondition]::new(
            [Windows.Automation.AutomationElement]::NameProperty, $name,
            [Windows.Automation.PropertyConditionFlags]::IgnoreCase)
    }
    $identities = @($identities) + [Windows.Automation.PropertyCondition]::new(
        [Windows.Automation.AutomationElement]::AutomationIdProperty, $stopId)
    $identity = [Windows.Automation.OrCondition]::new([Windows.Automation.Condition[]]$identities)
    $enabled = [Windows.Automation.PropertyCondition]::new(
        [Windows.Automation.AutomationElement]::IsEnabledProperty, $true)
    $condition = [Windows.Automation.AndCondition]::new([Windows.Automation.Condition[]]@($button, $enabled, $identity))
    $shortStop = [Windows.Automation.PropertyCondition]::new(
        [Windows.Automation.AutomationElement]::NameProperty, 'Stop',
        [Windows.Automation.PropertyConditionFlags]::IgnoreCase)
    $composerStop = [Windows.Automation.AndCondition]::new([Windows.Automation.Condition[]]@($button, $enabled, $shortStop))
} catch {
    Write-State 'unavailable' 'Windows UI Automation initialization failed. Run in Windows PowerShell 5.1.'
    exit 1
}
$watch = [Diagnostics.Stopwatch]::StartNew()
$last = ''
$nextHeartbeat = 0
$windowMissingSince = $null
if ($InspectComposer) {
    $lastWindow = [IntPtr]::Zero
    Write-State 'inspection' 'Hover over Send or Stop in ChatGPT. The probe prints hovered window and button metadata.'
    while ($watch.Elapsed.TotalSeconds -lt $Seconds) {
        if ($target) {
            $target.Refresh()
            if ($target.HasExited) { Write-State 'disconnected' 'Target process exited.'; exit 0 }
        }
        $cursor = New-Object 'ChatGptWindow+Point'
        if ([ChatGptWindow]::GetPhysicalCursorPos([ref]$cursor)) {
            $underPointer = [ChatGptWindow]::WindowFromPhysicalPoint($cursor)
            $windowHandle = [ChatGptWindow]::GetAncestor($underPointer, 2)
            [uint32]$ownerId = 0
            $null = [ChatGptWindow]::GetWindowThreadProcessId($windowHandle, [ref]$ownerId)
            $owner = Get-Process -Id $ownerId -ErrorAction SilentlyContinue
            $inspectWindow = if ($target) {
                $ownerId -eq $target.Id
            } else {
                $true
            }
            if ($windowHandle -ne [IntPtr]::Zero -and $windowHandle -ne $lastWindow) {
                $lastWindow = $windowHandle
                Write-State 'hovered-window' "Process='$($owner.ProcessName)' PID=$ownerId Inspecting=$([bool]$inspectWindow)"
            }
            if ($windowHandle -ne [IntPtr]::Zero -and $inspectWindow) {
                try {
                    $point = [Windows.Point]::new($cursor.X, $cursor.Y)
                    $element = [Windows.Automation.AutomationElement]::FromPoint($point)
                    for ($i = 0; $element -and $i -lt 6; $i++) {
                        $current = $element.Current
                        if ($current.ControlType -eq [Windows.Automation.ControlType]::Button) {
                            $details = "Name='$($current.Name)' AutomationId='$($current.AutomationId)' Enabled=$($current.IsEnabled) ProviderPID=$($current.ProcessId)"
                            if ($details -ne $last) {
                                Write-State 'hovered-button' $details
                                $last = $details
                            }
                            break
                        }
                        $element = [Windows.Automation.TreeWalker]::RawViewWalker.GetParent($element)
                    }
                } catch [Windows.Automation.ElementNotAvailableException] {
                    # The composer can replace its button while a sample is being taken.
                } catch {
                    $details = $_.Exception.GetBaseException().Message
                    if ($details -ne $last) {
                        Write-State 'hover-unavailable' $details
                        $last = $details
                    }
                }
            }
        }
        Start-Sleep -Milliseconds 200
    }
    if (-not $last) { Write-State 'not-observed' 'No accessible button was found under the pointer.' }
    Write-State 'finished' 'Inspection complete'
    exit 0
}
function Get-TextSignal([IntPtr]$handle, [bool]$browser = $false) {
    $state = 'unavailable'
    $reason = 'No ChatGPT window handle'
    $match = $null
    if ($handle -ne [IntPtr]::Zero) {
        try {
            $desktop = if ([ChatGptWindow]::IsCurrent($handle)) { 'current desktop' } else { 'other virtual desktop' }
            $visibility = if ([ChatGptWindow]::IsIconic($handle)) { 'minimized' } else { 'restored' }
            if ($scanWindows -and ($desktop -ne 'current desktop' -or $visibility -ne 'restored')) {
                return @{ State = 'unavailable'; Reason = 'Waiting for a restored ChatGPT window on this desktop'; Match = $null }
            }
            $root = [Windows.Automation.AutomationElement]::FromHandle($handle)
            if ($browser) {
                $editCondition = [Windows.Automation.PropertyCondition]::new(
                    [Windows.Automation.AutomationElement]::ControlTypeProperty,
                    [Windows.Automation.ControlType]::Edit)
                $address = $root.FindAll([Windows.Automation.TreeScope]::Descendants, $editCondition) |
                    Where-Object { $_.Current.Name -in @('Address and search bar', 'Search or enter address') } |
                    Select-Object -First 1
                $value = $null
                if (-not $address -or
                    -not $address.TryGetCurrentPattern([Windows.Automation.ValuePattern]::Pattern, [ref]$value) -or
                    $value.Current.Value -notmatch '^(?:https://)?chatgpt\.com(?:/|$)') {
                    return @{ State = 'unavailable'; Reason = 'Waiting for an active ChatGPT browser tab'; Match = $null }
                }
                $documentCondition = [Windows.Automation.PropertyCondition]::new(
                    [Windows.Automation.AutomationElement]::ControlTypeProperty,
                    [Windows.Automation.ControlType]::Document)
                $root = $root.FindFirst([Windows.Automation.TreeScope]::Descendants, $documentCondition)
                if (-not $root) {
                    return @{ State = 'unavailable'; Reason = 'ChatGPT browser tab is loading'; Match = $null }
                }
            }
            $found = $root.FindFirst([Windows.Automation.TreeScope]::Descendants, $condition)
            $composerMatch = $false
            if (-not $found -and -not $browser -and -not $PSBoundParameters.ContainsKey('StopName')) {
                # The desktop composer exposes an enabled "Stop" with no automation ID.
                # Its position changes when the realtime panel is open.
                $desktopStops = @(
                    $root.FindAll([Windows.Automation.TreeScope]::Descendants, $composerStop) |
                        Where-Object { -not $_.Current.IsOffscreen -and -not $_.Current.AutomationId }
                )
                if ($desktopStops.Count -eq 1) {
                    $found = $desktopStops[0]
                    $composerMatch = $true
                }
            }
            if (-not $found -and -not $PSBoundParameters.ContainsKey('StopName')) {
                $window = $root.Current.BoundingRectangle
                if (-not $window.IsEmpty) {
                    $nearComposer = @(
                        foreach ($control in $root.FindAll([Windows.Automation.TreeScope]::Descendants, $composerStop)) {
                            $properties = $control.Current
                            $bounds = $properties.BoundingRectangle
                            if (-not $properties.IsOffscreen -and -not $bounds.IsEmpty) {
                                $x = $bounds.X + $bounds.Width / 2
                                $y = $bounds.Y + $bounds.Height / 2
                                if ($window.Contains($x, $y) -and $x -ge ($window.X + .45 * $window.Width) -and
                                    $y -ge ($window.Y + .65 * $window.Height)) {
                                    $control
                                }
                            }
                        }
                    )
                    if ($nearComposer.Count -eq 1) {
                        $found = $nearComposer[0]
                        $composerMatch = $true
                    }
                }
            }
            if ($found -and $found.Current.IsEnabled) {
                $state = 'candidate'
                $match = if ($composerMatch) { 'composer Stop button' }
                    elseif ($stopNames -contains $found.Current.Name) { 'configured name' }
                    else { 'configured automation ID' }
                $reason = "Stop button found ($visibility, $desktop)"
            } else {
                $state = 'not-observed'
                $reason = "Enabled stop button absent ($visibility, $desktop)"
            }
        } catch {
            $reason = 'UI Automation or desktop state unavailable'
        }
    }
    return @{ State = $state; Reason = $reason; Match = $match }
}
while ($watch.Elapsed.TotalSeconds -lt $Seconds) {
    if ($scanWindows) {
        $signal = @{ State = 'unavailable'; Reason = 'Waiting for a ChatGPT window'; Match = $null }
        $desktopProcesses = @(Get-Process -Name ChatGPT -ErrorAction SilentlyContinue)
        foreach ($process in $desktopProcesses) {
            foreach ($handle in [ChatGptWindow]::VisibleWindows([uint32]$process.Id)) {
                $observed = Get-TextSignal $handle
                if ($observed.State -eq 'candidate') { $signal = $observed; break }
                if ($signal.State -eq 'unavailable') { $signal = $observed }
            }
            if ($signal.State -eq 'candidate') { break }
        }
        if ($signal.State -ne 'candidate') {
            $browsers = @($supportedProcesses | Where-Object { $_ -ine 'ChatGPT' })
            $windows = @(Get-Process -Name $browsers -ErrorAction SilentlyContinue |
                Where-Object MainWindowHandle | Select-Object -First 6)
            foreach ($window in $windows) {
                $observed = Get-TextSignal $window.MainWindowHandle $true
                if ($observed.State -eq 'candidate') { $signal = $observed; break }
                if ($signal.State -eq 'unavailable') { $signal = $observed }
            }
        }
    } else {
        $target.Refresh()
        if ($target.HasExited) { Write-State 'disconnected' 'ChatGPT process exited. Re-run with its new PID.'; exit 0 }
        $handle = $target.MainWindowHandle
        if ($Heartbeat -and $handle -eq [IntPtr]::Zero) {
            if ($null -eq $windowMissingSince) { $windowMissingSince = $watch.ElapsedMilliseconds }
            if ($watch.ElapsedMilliseconds - $windowMissingSince -ge 3000) {
                Write-State 'disconnected' 'ChatGPT window closed. Waiting for it to reopen.'
                exit 0
            }
        } else {
            $windowMissingSince = $null
        }
        $signal = Get-TextSignal $handle ($target.ProcessName -ine 'ChatGPT')
    }
    $state, $reason, $match = $signal.State, $signal.Reason, $signal.Match
    $signature = "$state|$reason|$match"
    if ($signature -ne $last -or ($Heartbeat -and $watch.ElapsedMilliseconds -ge $nextHeartbeat)) {
        Write-State $state $reason $match
        $last = $signature
        $nextHeartbeat = $watch.ElapsedMilliseconds + 2000
    }
    Start-Sleep -Milliseconds 400
}
Write-State 'finished' 'Probe complete'
