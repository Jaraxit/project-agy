#Requires -Version 5.1
<#
.SYNOPSIS
    Project AGY / AGYstorm v2.4.7.3 - Native Windows WPF Setup Wizard.
.DESCRIPTION
    Zero-Python-prerequisite GUI installer in Project AGY's obsidian/red (or violet AGYstorm) palette.
    Runs install.ps1 asynchronously with live progress and scrolling log output.
#>
param(
    [ValidateSet('en', 'ru')]
    [string]$Lang = 'en',
    [string]$PreviewScreenshot = '',
    [string]$InstallDir = ''
)

$ErrorActionPreference = 'Stop'
$AppVersion = '2.4.7.3'
$ScriptRoot = if ($PSScriptRoot) { $PSScriptRoot } else { (Get-Location).Path }
$RepoRoot = Split-Path -Parent $ScriptRoot
$DisplayDefaultDir = if ($InstallDir) { $InstallDir } elseif ($PreviewScreenshot) { '%LOCALAPPDATA%\Project AGY' } else { Join-Path $env:LOCALAPPDATA 'Project AGY' }

Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase, System.Windows.Forms, System.Drawing

$I18N = @{
    en = @{
        Removed        = 'Managed files removed. Your settings and models were kept.'
        ConfirmRemove  = 'Remove installed Project AGY files from this folder? Settings, models, the Python environment and external integrations will be kept.'
        WithWarnings   = 'Installed with warnings. Check the log for missing downloads.'
        InvalidPath    = 'Choose a dedicated local folder.'
        Title          = "Project AGY Setup · v$AppVersion"
        Subtitle       = 'Modular Windows AI Ecosystem — Setup Wizard'
        EditionLbl     = 'EDITION'
        AgyDesc        = 'Full adaptive build · GPU/CPU · #E61C1D'
        StormDesc      = 'CPU-only low-RAM laptops · #7A14FF'
        DirLbl         = 'INSTALL LOCATION'
        Browse         = 'Browse...'
        ModulesLbl     = 'MODULES (5)'
        ModQt          = 'AgyQuickTask / Nevada (Voice & Silent)'
        ModDive        = 'AgyDive (Visual Screen Agent)'
        ModPhone       = 'AgyPhone (Android Calls & Bridge)'
        ModConsole     = 'AgyConsole (Live Diff & Swarm Matrix)'
        ModScout       = 'AgyScout (Optional read-only — OFF by default)'
        OptionsLbl     = 'SPEECH & INTEGRATION'
        OptTiny        = 'Download TinyASR (~38 MB, Recommended)'
        OptTts         = 'Download TTS Voice (Silero v5 / Piper)'
        OptMcp         = 'Register Antigravity MCP (52 tools)'
        OptShortcuts   = 'Desktop & Start Menu shortcuts'
        OptHubShortcut = 'Create AgyHub Desktop shortcut (Electron)'
        OptAutostart   = 'Start automatically with Windows'
        BtnInstall     = 'Install Project AGY'
        BtnUninstall   = 'Uninstall'
        BtnLaunch      = 'Launch now'
        StatusReady    = "Ready to install Project AGY v$AppVersion."
        StatusWorking  = 'Installing... please wait.'
        StatusDone     = 'Installation completed successfully!'
        StatusFail     = 'Installation failed. See log below.'
    }
    ru = @{
        Removed        = 'Файлы программы удалены. Настройки и модели сохранены.'
        ConfirmRemove  = 'Удалить файлы программы из этой папки? Настройки, модели, среда Python и внешние интеграции сохранятся.'
        WithWarnings   = 'Установлено с предупреждениями. Проверьте загрузки в журнале.'
        InvalidPath    = 'Выберите отдельную локальную папку.'
        Title          = "Установка Project AGY · v$AppVersion"
        Subtitle       = 'Модульная ИИ-экосистема для Windows — мастер установки'
        EditionLbl     = 'РЕДАКЦИЯ'
        AgyDesc        = 'Полная сборка · GPU/CPU · #E61C1D'
        StormDesc      = 'CPU-only для слабых ПК · #7A14FF'
        DirLbl         = 'ПАПКА УСТАНОВКИ'
        Browse         = 'Обзор...'
        ModulesLbl     = 'МОДУЛИ (5)'
        ModQt          = 'AgyQuickTask / Nevada (голос и тихий режим)'
        ModDive        = 'AgyDive (визуальный агент экрана)'
        ModPhone       = 'AgyPhone (звонки и мост Android)'
        ModConsole     = 'AgyConsole (живая матрица диффов и Swarm)'
        ModScout       = 'AgyScout (опц. read-only — выкл. по умолчанию)'
        OptionsLbl     = 'РЕЧЬ И ИНТЕГРАЦИЯ'
        OptTiny        = 'Скачать TinyASR (~38 МБ, рекомендуется)'
        OptTts         = 'Скачать голос TTS (Silero v5 / Piper)'
        OptMcp         = 'Подключить MCP Antigravity (52 инструмента)'
        OptShortcuts   = 'Ярлыки на Рабочем столе и в Пуске'
        OptHubShortcut = 'Создать ярлык AgyHub на рабочем столе (Electron)'
        OptAutostart   = 'Автозапуск вместе с Windows'
        BtnInstall     = 'Установить Project AGY'
        BtnUninstall   = 'Удалить'
        BtnLaunch      = 'Запустить сейчас'
        StatusReady    = "Готово к установке Project AGY v$AppVersion."
        StatusWorking  = 'Идёт установка… подождите.'
        StatusDone     = 'Установка успешно завершена!'
        StatusFail     = 'Ошибка установки. Подробности в логе.'
    }
}

$XAML = @'
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="Project AGY Setup"
        Width="780" Height="784"
        MinWidth="740" MinHeight="744"
        WindowStartupLocation="CenterScreen"
        ResizeMode="CanMinimize"
        Background="#050507"
        Foreground="#F7F5F4"
        FontFamily="Segoe UI">
  <Window.Resources>
    <Style TargetType="CheckBox">
      <Setter Property="Foreground" Value="#E7E5E4"/>
      <Setter Property="FontSize" Value="12.5"/>
      <Setter Property="Margin" Value="0,4,0,4"/>
      <Setter Property="VerticalContentAlignment" Value="Center"/>
    </Style>
    <Style x:Key="CardBorder" TargetType="Border">
      <Setter Property="Background" Value="#0E0D11"/>
      <Setter Property="BorderBrush" Value="#24222A"/>
      <Setter Property="BorderThickness" Value="1"/>
      <Setter Property="CornerRadius" Value="12"/>
      <Setter Property="Padding" Value="14"/>
    </Style>
    <Style x:Key="SectionLabel" TargetType="TextBlock">
      <Setter Property="Foreground" Value="#8E8994"/>
      <Setter Property="FontSize" Value="10.5"/>
      <Setter Property="FontWeight" Value="Bold"/>
      <Setter Property="Margin" Value="0,0,0,8"/>
    </Style>
  </Window.Resources>

  <Grid Margin="20">
    <Grid.RowDefinitions>
      <RowDefinition Height="Auto"/>
      <RowDefinition Height="Auto"/>
      <RowDefinition Height="Auto"/>
      <RowDefinition Height="Auto"/>
      <RowDefinition Height="*" MinHeight="125"/>
      <RowDefinition Height="Auto"/>
    </Grid.RowDefinitions>

    <!-- Header -->
    <Grid Grid.Row="0" Margin="0,0,0,14">
      <Grid.ColumnDefinitions>
        <ColumnDefinition Width="Auto"/>
        <ColumnDefinition Width="*"/>
        <ColumnDefinition Width="Auto"/>
      </Grid.ColumnDefinitions>
      <Border x:Name="LogoBox" Grid.Column="0" Width="46" Height="46" CornerRadius="13" Background="#E61C1D" Margin="0,0,14,0">
        <TextBlock Text="AGY" Foreground="#050507" FontWeight="Black" FontSize="15" HorizontalAlignment="Center" VerticalAlignment="Center"/>
      </Border>
      <StackPanel Grid.Column="1" VerticalAlignment="Center">
        <StackPanel Orientation="Horizontal">
          <TextBlock x:Name="TxtTitle" Text="Project AGY Setup" FontSize="20" FontWeight="Bold" Foreground="#FFFFFF"/>
          <Border Background="#1B1921" BorderBrush="#35313E" BorderThickness="1" CornerRadius="6" Padding="7,2" Margin="10,2,0,2" VerticalAlignment="Center">
            <TextBlock x:Name="TxtVerBadge" Text="v2.4.7.3" FontSize="11" FontWeight="SemiBold" FontFamily="Consolas" Foreground="#C4BFCB"/>
          </Border>
        </StackPanel>
        <TextBlock x:Name="TxtSubtitle" Text="Modular Windows AI Ecosystem" FontSize="12" Foreground="#9D9696" Margin="0,2,0,0"/>
      </StackPanel>
      <StackPanel Grid.Column="2" Orientation="Horizontal" VerticalAlignment="Center">
        <Button x:Name="BtnLangEn" Content="EN" Width="40" Height="28" Margin="0,0,4,0" Background="#E61C1D" Foreground="#FFFFFF" FontWeight="Bold" BorderThickness="0" Cursor="Hand"/>
        <Button x:Name="BtnLangRu" Content="RU" Width="40" Height="28" Background="#191720" Foreground="#B5B0BA" FontWeight="Bold" BorderBrush="#2D2A35" BorderThickness="1" Cursor="Hand"/>
      </StackPanel>
    </Grid>

    <!-- Edition Selector -->
    <Border Grid.Row="1" Style="{StaticResource CardBorder}" Margin="0,0,0,12">
      <StackPanel>
        <TextBlock x:Name="LblEdition" Text="EDITION" Style="{StaticResource SectionLabel}"/>
        <Grid>
          <Grid.ColumnDefinitions>
            <ColumnDefinition Width="*"/>
            <ColumnDefinition Width="10"/>
            <ColumnDefinition Width="*"/>
          </Grid.ColumnDefinitions>
          <Border x:Name="CardAgy" Grid.Column="0" Background="#191114" BorderBrush="#E61C1D" BorderThickness="1.6" CornerRadius="10" Padding="12" Cursor="Hand">
            <StackPanel>
              <RadioButton x:Name="RbAgy" IsChecked="True" Content="Project AGY" Foreground="#FFFFFF" FontWeight="Bold" FontSize="13.5"/>
              <TextBlock x:Name="TxtAgyDesc" Text="Full adaptive build · GPU/CPU · #E61C1D" Foreground="#B5A9AD" FontSize="11.5" Margin="20,3,0,0"/>
            </StackPanel>
          </Border>
          <Border x:Name="CardStorm" Grid.Column="2" Background="#121118" BorderBrush="#2C2836" BorderThickness="1.2" CornerRadius="10" Padding="12" Cursor="Hand">
            <StackPanel>
              <RadioButton x:Name="RbStorm" Content="Project AGYstorm" Foreground="#FFFFFF" FontWeight="Bold" FontSize="13.5"/>
              <TextBlock x:Name="TxtStormDesc" Text="CPU-only low-RAM laptops · #7A14FF" Foreground="#A9A4B5" FontSize="11.5" Margin="20,3,0,0"/>
            </StackPanel>
          </Border>
        </Grid>
      </StackPanel>
    </Border>

    <!-- Install Path -->
    <Border Grid.Row="2" Style="{StaticResource CardBorder}" Margin="0,0,0,12">
      <StackPanel>
        <TextBlock x:Name="LblDir" Text="INSTALL LOCATION" Style="{StaticResource SectionLabel}"/>
        <Grid>
          <Grid.ColumnDefinitions>
            <ColumnDefinition Width="*"/>
            <ColumnDefinition Width="8"/>
            <ColumnDefinition Width="104"/>
          </Grid.ColumnDefinitions>
          <TextBox x:Name="TxtDir" Grid.Column="0" Height="32" Padding="10,6" Background="#070709" Foreground="#F7F5F4" BorderBrush="#2D2A35" BorderThickness="1" FontFamily="Consolas" FontSize="12" VerticalContentAlignment="Center"/>
          <Button x:Name="BtnBrowse" Grid.Column="2" Content="Browse..." Height="32" Background="#1C1A23" Foreground="#F7F5F4" BorderBrush="#332F3D" BorderThickness="1" FontWeight="SemiBold" Cursor="Hand"/>
        </Grid>
      </StackPanel>
    </Border>

    <!-- Modules & Options -->
    <Grid Grid.Row="3" Margin="0,0,0,12">
      <Grid.ColumnDefinitions>
        <ColumnDefinition Width="*"/>
        <ColumnDefinition Width="12"/>
        <ColumnDefinition Width="*"/>
      </Grid.ColumnDefinitions>
      <Border Grid.Column="0" Style="{StaticResource CardBorder}">
        <StackPanel>
          <TextBlock x:Name="LblModules" Text="MODULES (5)" Style="{StaticResource SectionLabel}"/>
          <CheckBox x:Name="ChkModQt" IsChecked="True" Content="AgyQuickTask / Nevada"/>
          <CheckBox x:Name="ChkModDive" IsChecked="True" Content="AgyDive"/>
          <CheckBox x:Name="ChkModPhone" IsChecked="True" Content="AgyPhone"/>
          <CheckBox x:Name="ChkModConsole" IsChecked="True" Content="AgyConsole"/>
          <CheckBox x:Name="ChkModScout" IsChecked="False" Content="AgyScout (OFF by default)"/>
        </StackPanel>
      </Border>
      <Border Grid.Column="2" Style="{StaticResource CardBorder}">
        <StackPanel>
          <TextBlock x:Name="LblOptions" Text="SPEECH &amp; INTEGRATION" Style="{StaticResource SectionLabel}"/>
          <CheckBox x:Name="ChkTiny" IsChecked="True" Content="Download TinyASR (~38 MB)"/>
          <CheckBox x:Name="ChkTts" IsChecked="True" Content="Download TTS Voice"/>
          <CheckBox x:Name="ChkMcp" IsChecked="True" Content="Register Antigravity MCP"/>
          <CheckBox x:Name="ChkShortcuts" IsChecked="True" Content="Desktop &amp; Start Menu shortcuts"/>
          <CheckBox x:Name="ChkHubShortcut" IsChecked="True" Content="Create AgyHub Desktop shortcut (Electron)"/>
          <CheckBox x:Name="ChkAutostart" IsChecked="False" Content="Start with Windows"/>
        </StackPanel>
      </Border>
    </Grid>

    <!-- Progress & Log -->
    <Border Grid.Row="4" Style="{StaticResource CardBorder}" Margin="0,0,0,12">
      <Grid>
        <Grid.RowDefinitions>
          <RowDefinition Height="Auto"/>
          <RowDefinition Height="Auto"/>
          <RowDefinition Height="*" MinHeight="125"/>
        </Grid.RowDefinitions>
        <TextBlock x:Name="TxtStatus" Grid.Row="0" Text="Ready." Foreground="#D6D3D8" FontSize="12" Margin="0,0,0,6"/>
        <ProgressBar x:Name="ProgBar" Grid.Row="1" Height="7" Minimum="0" Maximum="100" Value="0" Background="#1C1A23" Foreground="#E61C1D" BorderThickness="0" Margin="0,0,0,8"/>
        <TextBox x:Name="TxtLog" Grid.Row="2" MinHeight="74" IsReadOnly="True" VerticalScrollBarVisibility="Auto" Background="#070709" Foreground="#9EE6B6" BorderBrush="#24222A" BorderThickness="1" FontFamily="Consolas" FontSize="11" TextWrapping="Wrap" Padding="8" Text="Project AGY Setup v2.4.7.3 initialized.&#x0a;Select edition and modules, then click Install."/>
      </Grid>
    </Border>

    <!-- Footer Buttons -->
    <Grid Grid.Row="5">
      <Grid.ColumnDefinitions>
        <ColumnDefinition Width="Auto"/>
        <ColumnDefinition Width="*"/>
        <ColumnDefinition Width="Auto"/>
        <ColumnDefinition Width="Auto"/>
      </Grid.ColumnDefinitions>
      <Button x:Name="BtnUninstall" Grid.Column="0" Content="Uninstall" Height="36" Padding="16,0" Background="#191720" Foreground="#F87171" BorderBrush="#3B2428" BorderThickness="1" FontWeight="SemiBold" Cursor="Hand"/>
      <Button x:Name="BtnLaunch" Grid.Column="2" Content="Launch now" Height="36" Padding="16,0" Margin="0,0,8,0" Background="#16A34A" Foreground="#FFFFFF" BorderThickness="0" FontWeight="Bold" IsEnabled="False" Visibility="Collapsed" Cursor="Hand"/>
      <Button x:Name="BtnInstall" Grid.Column="3" Content="Install Project AGY" Height="36" Padding="24,0" Background="#E61C1D" Foreground="#FFFFFF" BorderThickness="0" FontWeight="Bold" FontSize="13" Cursor="Hand"/>
    </Grid>
  </Grid>
</Window>
'@

$reader = New-Object System.Xml.XmlNodeReader ([xml]$XAML)
$win = [Windows.Markup.XamlReader]::Load($reader)

$ctrl = @{}
foreach ($name in @(
    'LogoBox', 'TxtTitle', 'TxtVerBadge', 'TxtSubtitle', 'BtnLangEn', 'BtnLangRu',
    'LblEdition', 'CardAgy', 'CardStorm', 'RbAgy', 'RbStorm', 'TxtAgyDesc', 'TxtStormDesc',
    'LblDir', 'TxtDir', 'BtnBrowse', 'LblModules', 'ChkModQt', 'ChkModDive', 'ChkModPhone',
    'ChkModConsole', 'ChkModScout', 'LblOptions', 'ChkTiny', 'ChkTts', 'ChkMcp', 'ChkShortcuts',
    'ChkHubShortcut', 'ChkAutostart', 'TxtStatus', 'ProgBar', 'TxtLog', 'BtnUninstall', 'BtnLaunch', 'BtnInstall'
)) {
    $ctrl[$name] = $win.FindName($name)
}

$ctrl['TxtDir'].Text = $DisplayDefaultDir
$script:CurrentLang = $Lang
$script:IsRunning = $false
$script:ActiveProc = $null
$script:LogFile = ''
$script:LogOffset = 0
$script:PollTimer = $null
$script:PreviewTimer = $null
$script:ActiveIsUninstall = $false

function Brush([string]$Hex) {
    return (New-Object System.Windows.Media.BrushConverter).ConvertFromString($Hex)
}

function Update-Theme {
    $isStorm = [bool]$ctrl['RbStorm'].IsChecked
    $accent = if ($isStorm) { '#7A14FF' } else { '#E61C1D' }
    $ctrl['LogoBox'].Background = Brush $accent
    $ctrl['BtnInstall'].Background = Brush $accent
    $ctrl['ProgBar'].Foreground = Brush $accent
    if ($isStorm) {
        $ctrl['CardStorm'].BorderBrush = Brush '#7A14FF'
        $ctrl['CardStorm'].BorderThickness = [System.Windows.Thickness]::new(1.6)
        $ctrl['CardStorm'].Background = Brush '#171026'
        $ctrl['CardAgy'].BorderBrush = Brush '#2C2836'
        $ctrl['CardAgy'].BorderThickness = [System.Windows.Thickness]::new(1.2)
        $ctrl['CardAgy'].Background = Brush '#121118'
    } else {
        $ctrl['CardAgy'].BorderBrush = Brush '#E61C1D'
        $ctrl['CardAgy'].BorderThickness = [System.Windows.Thickness]::new(1.6)
        $ctrl['CardAgy'].Background = Brush '#191114'
        $ctrl['CardStorm'].BorderBrush = Brush '#2C2836'
        $ctrl['CardStorm'].BorderThickness = [System.Windows.Thickness]::new(1.2)
        $ctrl['CardStorm'].Background = Brush '#121118'
    }
    if ($script:CurrentLang -eq 'en') {
        $ctrl['BtnLangEn'].Background = Brush $accent
        $ctrl['BtnLangEn'].Foreground = Brush '#FFFFFF'
        $ctrl['BtnLangRu'].Background = Brush '#191720'
        $ctrl['BtnLangRu'].Foreground = Brush '#B5B0BA'
    } else {
        $ctrl['BtnLangRu'].Background = Brush $accent
        $ctrl['BtnLangRu'].Foreground = Brush '#FFFFFF'
        $ctrl['BtnLangEn'].Background = Brush '#191720'
        $ctrl['BtnLangEn'].Foreground = Brush '#B5B0BA'
    }
}

function Apply-Language([string]$NewLang) {
    $script:CurrentLang = $NewLang
    $d = $I18N[$NewLang]
    $win.Title = $d.Title
    $ctrl['TxtTitle'].Text = if ($NewLang -eq 'ru') { 'Установка Project AGY' } else { 'Project AGY Setup' }
    $ctrl['TxtSubtitle'].Text = $d.Subtitle
    $ctrl['LblEdition'].Text = $d.EditionLbl
    $ctrl['TxtAgyDesc'].Text = $d.AgyDesc
    $ctrl['TxtStormDesc'].Text = $d.StormDesc
    $ctrl['LblDir'].Text = $d.DirLbl
    $ctrl['BtnBrowse'].Content = $d.Browse
    $ctrl['LblModules'].Text = $d.ModulesLbl
    $ctrl['ChkModQt'].Content = $d.ModQt
    $ctrl['ChkModDive'].Content = $d.ModDive
    $ctrl['ChkModPhone'].Content = $d.ModPhone
    $ctrl['ChkModConsole'].Content = $d.ModConsole
    $ctrl['ChkModScout'].Content = $d.ModScout
    $ctrl['LblOptions'].Text = $d.OptionsLbl
    $ctrl['ChkTiny'].Content = $d.OptTiny
    $ctrl['ChkTts'].Content = $d.OptTts
    $ctrl['ChkMcp'].Content = $d.OptMcp
    $ctrl['ChkShortcuts'].Content = $d.OptShortcuts
    $ctrl['ChkHubShortcut'].Content = $d.OptHubShortcut
    $ctrl['ChkAutostart'].Content = $d.OptAutostart
    $ctrl['BtnInstall'].Content = $d.BtnInstall
    $ctrl['BtnUninstall'].Content = $d.BtnUninstall
    $ctrl['BtnLaunch'].Content = $d.BtnLaunch
    if (-not $script:IsRunning) {
        $ctrl['TxtStatus'].Text = $d.StatusReady
    }
    Update-Theme
}

function Append-Log([string]$Line) {
    $win.Dispatcher.Invoke([action]{
        $ctrl['TxtLog'].AppendText("$Line`r`n")
        $ctrl['TxtLog'].ScrollToEnd()
    })
}

function Start-InstallerProcess([bool]$IsUninstall) {
    if ($script:IsRunning) { return }
    $d = $I18N[$script:CurrentLang]
    $targetDir = [Environment]::ExpandEnvironmentVariables($ctrl['TxtDir'].Text.Trim()).TrimEnd('\')
    if ($targetDir -notmatch '^[A-Za-z]:[\\/].+' -or $targetDir -match '["\r\n]') {
        $ctrl['TxtStatus'].Text = $d.InvalidPath
        return
    }
    if ($IsUninstall) {
        $question = $d.ConfirmRemove + [Environment]::NewLine + $targetDir
        $choice = [Windows.MessageBox]::Show($win, $question, $d.BtnUninstall, 'YesNo', 'Warning', 'No')
        if ($choice -ne 'Yes') { return }
    }
    $script:IsRunning = $true
    $ctrl['BtnInstall'].IsEnabled = $false
    $ctrl['BtnUninstall'].IsEnabled = $false
    $ctrl['BtnLaunch'].Visibility = [System.Windows.Visibility]::Collapsed
    $ctrl['ProgBar'].IsIndeterminate = $true
    $ctrl['TxtStatus'].Text = $d.StatusWorking
    $ctrl['TxtLog'].Clear()

    $edition = if ([bool]$ctrl['RbStorm'].IsChecked) { 'agystorm' } else { 'agy' }

    $instScript = Join-Path $RepoRoot 'install.ps1'
    if (-not (Test-Path $instScript)) {
        $instScript = Join-Path $env:TEMP "install-project-agy-$AppVersion.ps1"
        Append-Log "[*] Downloading install.ps1..."
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        Invoke-WebRequest -Uri 'https://raw.githubusercontent.com/Jaraxit/project-agy/main/install.ps1' -OutFile $instScript -UseBasicParsing
    }

    $argList = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$instScript`"", '-Silent', '-InstallDir', "`"$targetDir`"", '-Edition', $edition)
    if ($IsUninstall) {
        $argList += '-Uninstall'
    } else {
        if (Test-Path -LiteralPath (Join-Path $RepoRoot 'agy\project_agy.py')) {
            $argList += @('-SourceDir', ('"' + $RepoRoot + '"'))
        }
        $mods = @()
        if ($ctrl['ChkModQt'].IsChecked)      { $mods += 'agyQuickTask' }
        if ($ctrl['ChkModDive'].IsChecked)    { $mods += 'agyDive' }
        if ($ctrl['ChkModPhone'].IsChecked)   { $mods += 'agyPhone' }
        if ($ctrl['ChkModConsole'].IsChecked) { $mods += 'agyConsole' }
        if ($ctrl['ChkModScout'].IsChecked)   { $mods += 'agyScout' }
        if ($mods.Count -eq 0) { $mods = @('agyQuickTask') }
        $argList += @('-Modules', ($mods -join ','))

        $models = @()
        if ($ctrl['ChkTiny'].IsChecked) { $models += 'tinyasr' }
        if ($ctrl['ChkTts'].IsChecked)  { $models += 'silero' }
        if ($models.Count -eq 0) {
            $argList += '-NoModels'
        } else {
            $argList += @('-Models', ($models -join ','))
        }
        if (-not $ctrl['ChkMcp'].IsChecked) { $argList += '-NoMcp' }
        if (-not $ctrl['ChkShortcuts'].IsChecked) { $argList += '-NoShortcuts' }
        if (-not $ctrl['ChkHubShortcut'].IsChecked) { $argList += '-NoAgyHubShortcut' }
        if ($ctrl['ChkAutostart'].IsChecked) { $argList += '-Autostart' }
    }

    $logFile = Join-Path $env:TEMP ("project_agy_setup_" + [guid]::NewGuid().ToString('N').Substring(0, 8) + ".log")
    [System.IO.File]::WriteAllText($logFile, "", (New-Object System.Text.UTF8Encoding($false)))
    $script:LogFile = $logFile
    $script:LogOffset = 0
    $script:ActiveIsUninstall = $IsUninstall

    $argList += @('-SetupLog', ('"' + $logFile + '"'))
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    $psi.Arguments = $argList -join ' '
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true

    $proc = New-Object System.Diagnostics.Process
    $proc.StartInfo = $psi
    $script:ActiveProc = $proc
    [void]$proc.Start()

    # Poll log file on the WPF UI thread (100% safe in Windows PowerShell 5.1 — zero threadpool runspace crashes)
    $script:PollTimer = New-Object System.Windows.Threading.DispatcherTimer
    $script:PollTimer.Interval = [TimeSpan]::FromMilliseconds(180)
    $script:PollTimer.Add_Tick({
        try {
            if ($script:LogFile -and (Test-Path $script:LogFile)) {
                $fs = New-Object System.IO.FileStream($script:LogFile, [System.IO.FileMode]::Open, [System.IO.FileAccess]::Read, [System.IO.FileShare]::ReadWrite)
                try {
                    if ($fs.Length -gt $script:LogOffset) {
                        [void]$fs.Seek($script:LogOffset, [System.IO.SeekOrigin]::Begin)
                        $sr = New-Object System.IO.StreamReader($fs, [System.Text.Encoding]::UTF8, $true)
                        $chunk = $sr.ReadToEnd()
                        $script:LogOffset = $fs.Length
                        if ($chunk) {
                            $ctrl['TxtLog'].AppendText($chunk)
                            $ctrl['TxtLog'].ScrollToEnd()
                        }
                    }
                } finally {
                    $fs.Close()
                }
            }
        } catch {}

        if ($script:ActiveProc -and $script:ActiveProc.HasExited) {
            $script:PollTimer.Stop()
            $code = $script:ActiveProc.ExitCode
            $script:IsRunning = $false
            $ctrl['ProgBar'].IsIndeterminate = $false
            $ctrl['BtnInstall'].IsEnabled = $true
            $ctrl['BtnUninstall'].IsEnabled = $true
            $dd = $I18N[$script:CurrentLang]
            if ($code -in @(0,2)) {
                $ctrl['ProgBar'].Value = 100
                $ctrl['TxtStatus'].Text = if ($script:ActiveIsUninstall) { $dd.Removed } elseif ($code -eq 2) { $dd.WithWarnings } else { $dd.StatusDone }
                if (-not $script:ActiveIsUninstall) {
                    $ctrl['BtnLaunch'].Visibility = [System.Windows.Visibility]::Visible
                    $ctrl['BtnLaunch'].IsEnabled = $true
                }
            } else {
                $ctrl['ProgBar'].Value = 0
                $ctrl['TxtStatus'].Text = $dd.StatusFail
            }
            if ($script:LogFile -and (Test-Path $script:LogFile)) {
                Remove-Item $script:LogFile -Force -ErrorAction SilentlyContinue
            }
        }
    })
    $script:PollTimer.Start()
}

# Wire UI events
$ctrl['BtnLangEn'].Add_Click({ Apply-Language 'en' })
$ctrl['BtnLangRu'].Add_Click({ Apply-Language 'ru' })
$ctrl['RbAgy'].Add_Checked({ Update-Theme })
$ctrl['RbStorm'].Add_Checked({ Update-Theme })
$ctrl['CardAgy'].Add_MouseLeftButtonUp({ $ctrl['RbAgy'].IsChecked = $true })
$ctrl['CardStorm'].Add_MouseLeftButtonUp({ $ctrl['RbStorm'].IsChecked = $true })
$ctrl['BtnBrowse'].Add_Click({
    $dlg = New-Object System.Windows.Forms.FolderBrowserDialog
    $dlg.SelectedPath = [Environment]::ExpandEnvironmentVariables($ctrl['TxtDir'].Text)
    if ($dlg.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) {
        $ctrl['TxtDir'].Text = $dlg.SelectedPath
    }
})
$ctrl['BtnInstall'].Add_Click({ Start-InstallerProcess $false })
$ctrl['BtnUninstall'].Add_Click({ Start-InstallerProcess $true })
$ctrl['BtnLaunch'].Add_Click({
    $targetDir = [Environment]::ExpandEnvironmentVariables($ctrl['TxtDir'].Text.Trim())
    $vbsName = if ([bool]$ctrl['RbStorm'].IsChecked) { 'Start Project AGYstorm.vbs' } else { 'Start Project AGY.vbs' }
    $vbs = Join-Path $targetDir $vbsName
    if (Test-Path $vbs) {
        Start-Process 'wscript.exe' -ArgumentList "`"$vbs`""
    }
    $win.Close()
})

Apply-Language $Lang

if ($PreviewScreenshot) {
    $win.ShowInTaskbar = $false
    $win.Add_ContentRendered({
        $script:PreviewTimer = New-Object System.Windows.Threading.DispatcherTimer
        $script:PreviewTimer.Interval = [TimeSpan]::FromMilliseconds(400)
        $script:PreviewTimer.Add_Tick({
            $script:PreviewTimer.Stop()
            $content = $win.Content
            $dpi = [System.Windows.Media.VisualTreeHelper]::GetDpi($win)
            $pxW = [int][Math]::Ceiling($content.ActualWidth * $dpi.DpiScaleX)
            $pxH = [int][Math]::Ceiling($content.ActualHeight * $dpi.DpiScaleY)
            $rtb = New-Object System.Windows.Media.Imaging.RenderTargetBitmap($pxW, $pxH, $dpi.PixelsPerInchX, $dpi.PixelsPerInchY, [System.Windows.Media.PixelFormats]::Pbgra32)
            $dv = New-Object System.Windows.Media.DrawingVisual
            $ctx = $dv.RenderOpen()
            $vb = New-Object System.Windows.Media.VisualBrush($content)
            $ctx.DrawRectangle((Brush '#050507'), $null, [System.Windows.Rect]::new(0, 0, $content.ActualWidth, $content.ActualHeight))
            $ctx.DrawRectangle($vb, $null, [System.Windows.Rect]::new(0, 0, $content.ActualWidth, $content.ActualHeight))
            $ctx.Close()
            $rtb.Render($dv)
            $enc = New-Object System.Windows.Media.Imaging.PngBitmapEncoder
            $enc.Frames.Add([System.Windows.Media.Imaging.BitmapFrame]::Create($rtb))
            $parent = Split-Path -Parent $PreviewScreenshot
            if ($parent -and -not (Test-Path $parent)) { New-Item -ItemType Directory -Force -Path $parent | Out-Null }
            $fs = [System.IO.File]::Open($PreviewScreenshot, [System.IO.FileMode]::Create)
            $enc.Save($fs)
            $fs.Close()
            $win.Close()
        })
        $script:PreviewTimer.Start()
    })
}

[void]$win.ShowDialog()
