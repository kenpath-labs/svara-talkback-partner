// Svara TalkBack Control: start, stop and choose the voice. Window.xaml is how it looks; the controls are standard, so Svara TalkBack can read them.
// Build: run build.cmd in this folder. It uses the compiler that comes with Windows.
using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Media;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Automation.Peers;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Media.Imaging;
using System.Windows.Threading;

[assembly: System.Reflection.AssemblyTitle("Svara TalkBack Control")]
[assembly: System.Reflection.AssemblyProduct("Svara TalkBack")]

static class TalkBack
{
    static readonly string Root = AppDomain.CurrentDomain.BaseDirectory;
    static readonly string Exe = Path.Combine(Root, @"program\nvda.exe");
    static readonly string Settings = Path.Combine(Root, @"program\userConfig\nvda.ini");
    static readonly string Setup = Path.Combine(Root, @"program\userConfig\addons\svaraReader\synthDrivers\_svara.json");
    static readonly string Log = Path.Combine(Path.GetTempPath(), "nvda.log");
    // The voice line inside [[svara]], before any other section starts.
    static readonly Regex VoiceLine = new Regex(@"(\[\[svara\]\][^\[]*?\n[ \t]*voice[ \t]*=[ \t]*)([^\r\n]*)");

    public static bool Installed { get { return File.Exists(Exe) && File.Exists(Setup); } }

    public static bool Running
    {
        get
        {
            return Readers().Exists(IsOurs);
        }
    }

    const string Unknown = "(Windows does not say where it is)";

    [DllImport("kernel32.dll", SetLastError = true)] static extern IntPtr OpenProcess(int access, bool inherit, int id);
    [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr handle);
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)] static extern bool QueryFullProcessImageName(IntPtr process, int flags, StringBuilder path, ref int size);

    // Where each running NVDA was started from. Svara TalkBack is an NVDA too, and the computer may have another one.
    static List<string> Readers()
    {
        var paths = new List<string>();
        foreach (Process p in Process.GetProcessesByName("nvda"))
            using (p)
            {
                IntPtr handle = OpenProcess(0x1000, false, p.Id);      // the least access that gives the path, also for protected programs
                if (handle == IntPtr.Zero)
                {
                    if (Marshal.GetLastWin32Error() != 87) paths.Add(Unknown);      // 87: it has just closed
                    continue;
                }
                var path = new StringBuilder(1024);
                int size = path.Capacity;
                paths.Add(QueryFullProcessImageName(handle, 0, path, ref size) ? path.ToString() : Unknown);
                CloseHandle(handle);
            }
        return paths;
    }

    static bool IsOurs(string path) { return string.Equals(path, Path.GetFullPath(Exe), StringComparison.OrdinalIgnoreCase); }

    // Starting or stopping would close it, and someone may depend on it.
    static void RefuseIfAnotherReader()
    {
        string other = null;
        for (int i = 0; i < 10; i++)
        {
            other = Readers().Find(p => !IsOurs(p));
            if (other != Unknown) break;
            Thread.Sleep(200);                       // perhaps it is only closing
        }
        if (other != null) throw new InvalidOperationException("Another NVDA screen reader is running. Close it first, then try again.\n\n" + other);
    }

    public static List<KeyValuePair<string, string>> Voices()
    {
        var setup = (Dictionary<string, object>)new JavaScriptSerializer().DeserializeObject(File.ReadAllText(Setup, Encoding.UTF8));
        var voices = new List<KeyValuePair<string, string>>();
        foreach (var v in (Dictionary<string, object>)setup["voices"])
            voices.Add(new KeyValuePair<string, string>(v.Key, (string)v.Value));
        return voices;
    }

    public static string Voice
    {
        get
        {
            Match m = File.Exists(Settings) ? VoiceLine.Match(File.ReadAllText(Settings, Encoding.UTF8)) : Match.Empty;
            return m.Success ? m.Groups[2].Value.Trim() : null;
        }
    }

    // Only while Svara TalkBack is off: it writes its own settings when it closes.
    static void SaveVoice(string name)
    {
        string old = File.ReadAllText(Settings, Encoding.UTF8), text;
        if (VoiceLine.IsMatch(old))
            text = VoiceLine.Replace(old, m => m.Groups[1].Value + name, 1);
        else if (old.Contains("[[svara]]"))
            text = new Regex(@"\[\[svara\]\]").Replace(old, "[[svara]]\r\n\t\tvoice = " + name, 1);
        else
            throw new InvalidOperationException("The Svara voice is not set up in Svara TalkBack's settings.");
        if (text == old) return;
        string temp = Settings + ".new";
        File.WriteAllText(temp, text, new UTF8Encoding(false));
        File.Replace(temp, Settings, null);          // never leaves a half written settings file
    }

    public static void Stop()
    {
        if (!Running) return;
        RefuseIfAnotherReader();
        using (Process.Start(new ProcessStartInfo(Exe, "-q") { UseShellExecute = true })) { }
        for (int i = 0; i < 100; i++)
        {
            Thread.Sleep(200);
            if (!Running) { Thread.Sleep(300); return; }
        }
        throw new TimeoutException("Svara TalkBack did not close. If it is showing a question, answer it and try again.");
    }

    // Returns once the Svara voice has loaded.
    public static void Start(string voice)
    {
        RefuseIfAnotherReader();
        if (voice != null) SaveVoice(voice);
        DateTime began = DateTime.UtcNow;
        using (Process.Start(new ProcessStartInfo(Exe) { UseShellExecute = true })) { }
        while ((DateTime.UtcNow - began).TotalSeconds < 120)
        {
            Thread.Sleep(500);
            if (File.Exists(Log) && File.GetLastWriteTimeUtc(Log) >= began && VoiceReady()) return;
            if ((DateTime.UtcNow - began).TotalSeconds > 15 && !Running)
                throw new InvalidOperationException("Svara TalkBack closed while it was starting.");
        }
        throw new TimeoutException("Svara TalkBack started, but the Svara voice did not load. The Windows voice is speaking instead.");
    }

    // NVDA starts a new log each time. After a crash the last of these lines tells who is speaking.
    public static bool VoiceReady()
    {
        try
        {
            using (var f = new FileStream(Log, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete))
            using (var r = new StreamReader(f, Encoding.UTF8))
            {
                string log = r.ReadToEnd();
                return log.LastIndexOf("Svara: voice ready", StringComparison.Ordinal) > log.LastIndexOf("Svara: the speech process stopped", StringComparison.Ordinal);
            }
        }
        catch (IOException) { return false; }
    }
}

public class VoiceItem : INotifyPropertyChanged
{
    public string Name { get; set; }
    public string About { get; set; }
    public string Initial { get { return Name.Substring(0, 1); } }
    bool used, sounding;
    public bool InUse { get { return used; } set { if (used != value) { used = value; Tell("Badge"); } } }
    public bool Sounding { get { return sounding; } set { if (sounding != value) { sounding = value; Tell("Playing"); Tell("Quiet"); } } }
    public Visibility Badge { get { return Show(used); } }
    public Visibility Playing { get { return Show(sounding); } }
    public Visibility Quiet { get { return Show(!sounding); } }
    static Visibility Show(bool on) { return on ? Visibility.Visible : Visibility.Collapsed; }
    void Tell(string name) { if (PropertyChanged != null) PropertyChanged(this, new PropertyChangedEventArgs(name)); }
    public event PropertyChangedEventHandler PropertyChanged;
}

class ControlWindow
{
    static readonly double[] Heights = { 18, 34, 58, 40, 78, 96, 62, 84, 46, 66, 30, 44, 20 };
    public readonly Window Window;
    readonly Button power, use;
    readonly TextBlock status, detail;
    readonly StackPanel voices, wave;
    readonly SoundPlayer player = new SoundPlayer();
    readonly DispatcherTimer timer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(1.5) }, sampleEnd = new DispatcherTimer();
    bool busy, playing;
    string shown;          // the saved voice the list was last set to

    public ControlWindow()
    {
        using (Stream s = Resource("Window.xaml")) Window = (Window)XamlReader.Load(s);
        if (SystemParameters.HighContrast) UseSystemColours();
        power = Find<Button>("power"); use = Find<Button>("use");
        status = Find<TextBlock>("status"); detail = Find<TextBlock>("detail");
        voices = Find<StackPanel>("voices"); wave = Find<StackPanel>("wave");
        using (Stream s = Resource("app.ico"))
        {
            var icon = BitmapDecoder.Create(s, BitmapCreateOptions.None, BitmapCacheOption.OnLoad);
            Window.Icon = icon.Frames[0];
            Find<Image>("logo").Source = icon.Frames[0];
        }
        foreach (double h in Heights)
        {
            var bar = new Border { Width = 10, Height = h, CornerRadius = new CornerRadius(5), Margin = new Thickness(0, 0, 10, 0), VerticalAlignment = VerticalAlignment.Center, RenderTransformOrigin = new Point(0.5, 0.5), RenderTransform = new ScaleTransform() };
            bar.SetResourceReference(Border.BackgroundProperty, "Glow");
            wave.Children.Add(bar);
        }
        foreach (var v in TalkBack.Voices())
        {
            string about = v.Value.StartsWith(v.Key + ", ") ? v.Value.Substring(v.Key.Length + 2) : v.Value;
            var item = new VoiceItem { Name = v.Key, About = about };
            var card = new RadioButton { Style = (Style)Window.Resources["Voice"], DataContext = item, Tag = v.Key, GroupName = "voices" };
            AutomationProperties.SetName(card, v.Value);
            AutomationProperties.SetAutomationId(card, "voice " + v.Key);
            AutomationProperties.SetHelpText(card, "Press Space to hear it");
            card.Checked += (s, e) => { StopSample(); Label(); };
            card.Click += (s, e) => { if (item.Sounding) StopSample(); else PlaySample(item); };      // mouse or Space
            voices.Children.Add(card);
        }

        power.Click += async (s, e) =>
        {
            if (TalkBack.Running) await Run("Stopping...", "", v => TalkBack.Stop());
            else await Run("Starting...", "Loading " + Selected + "'s voice", v => TalkBack.Start(v));
        };
        use.Click += async (s, e) =>
            await Run(TalkBack.Running ? "Changing voice..." : "Starting...", "Loading " + Selected + "'s voice", v => { TalkBack.Stop(); TalkBack.Start(v); });
        sampleEnd.Tick += (s, e) => StopSample();
        timer.Tick += (s, e) => { if (!busy) Look(); };
        Window.Closing += (s, e) => { if (busy) e.Cancel = true; };      // finish first, so the voice is never left half changed
        Window.Closed += (s, e) => player.Stop();
        Window.Loaded += (s, e) => power.Focus();
        Look();
        timer.Start();
    }

    static Stream Resource(string name) { return System.Reflection.Assembly.GetExecutingAssembly().GetManifestResourceStream(name); }
    T Find<T>(string name) where T : class { return (T)Window.FindName(name); }

    // With a Windows contrast theme on, the user's own colours win.
    void UseSystemColours()
    {
        foreach (string k in new[] { "Page", "Card", "Side", "Tint", "GlowText", "AccentText" }) Window.Resources[k] = SystemColors.WindowBrush;
        foreach (string k in new[] { "Ink", "Soft", "Line", "SideText", "SideSoft" }) Window.Resources[k] = SystemColors.WindowTextBrush;
        foreach (string k in new[] { "Accent", "Glow" }) Window.Resources[k] = SystemColors.HotTrackBrush;
    }

    IEnumerable<RadioButton> Cards { get { return voices.Children.OfType<RadioButton>(); } }

    string Selected
    {
        get { RadioButton c = Cards.FirstOrDefault(x => x.IsChecked == true); return c == null ? null : (string)c.Tag; }
    }

    // Shows what Svara TalkBack is doing now. Runs all the time, because it can also be started and stopped elsewhere.
    void Look()
    {
        string saved = shown;
        try { saved = TalkBack.Voice; } catch (IOException) { }      // being written just now: look again next time
        if (saved != shown || Selected == null)
        {
            shown = saved;
            (Cards.FirstOrDefault(x => (string)x.Tag == saved) ?? Cards.First()).IsChecked = true;
        }
        bool on = TalkBack.Running, ready = on && TalkBack.VoiceReady();
        foreach (RadioButton c in Cards)
        {
            var item = (VoiceItem)c.DataContext;
            bool used = ready && item.Name == saved;
            item.InUse = used;
            string name = item.Name + ", " + item.About + (used ? ", in use" : "");
            if (AutomationProperties.GetName(c) != name) AutomationProperties.SetName(c, name);
        }
        SetStatus(on ? "Svara TalkBack is on" : "Svara TalkBack is off", !on ? "Pick a voice, then press Start" : ready ? "Speaking with " + saved + "'s voice" : "The Windows voice is speaking. Svara is loading or has stopped");
        Text(power, on ? "S_top Svara TalkBack" : "_Start Svara TalkBack");
        power.SetResourceReference(Control.BackgroundProperty, on ? "SideText" : "Glow");
        power.SetResourceReference(Control.BorderBrushProperty, on ? "SideText" : "Glow");
        power.SetResourceReference(Control.ForegroundProperty, on ? "Side" : "GlowText");
        wave.Opacity = on || playing ? 1 : 0.35;
        Enable(true);
        Label();
    }

    void Label()
    {
        Text(use, (TalkBack.Running ? "_Use " : "Start with ") + Selected);
    }

    static void Text(Button b, string text) { if (!text.Equals(b.Content)) b.Content = text; }

    void Enable(bool on) { power.IsEnabled = use.IsEnabled = voices.IsEnabled = on; }

    void SetStatus(string text, string more)
    {
        if (detail.Text != more) detail.Text = more;
        if (status.Text == text) return;
        status.Text = text;
        Window.Title = text.TrimEnd('.') + " - Svara TalkBack Control";       // what a screen reader says for "where am I"
        var peer = UIElementAutomationPeer.FromElement(status);
        if (peer != null) peer.RaiseAutomationEvent(AutomationEvents.LiveRegionChanged);
    }

    void Move(bool on)
    {
        int i = 0;
        foreach (Border bar in wave.Children)
        {
            DoubleAnimation a = null;
            if (on && SystemParameters.ClientAreaAnimation)
                a = new DoubleAnimation(1, 0.25, TimeSpan.FromMilliseconds(260 + 47 * (i * 5 % 7))) { AutoReverse = true, RepeatBehavior = RepeatBehavior.Forever, EasingFunction = new SineEase { EasingMode = EasingMode.EaseInOut } };
            bar.RenderTransform.BeginAnimation(ScaleTransform.ScaleYProperty, a);
            i++;
        }
    }

    // Plays a short recorded sample of the chosen voice, without changing Svara TalkBack.
    void PlaySample(VoiceItem item)
    {
        try
        {
            string file = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, @"app\samples", item.Name + ".wav");
            player.SoundLocation = file;
            player.Play();
            sampleEnd.Interval = TimeSpan.FromSeconds((new FileInfo(file).Length - 44) / 48000.0);      // 24 kHz, 16 bit
            sampleEnd.Start();
            playing = item.Sounding = true;
            wave.Opacity = 1;
            Move(true);
        }
        catch (Exception e) { Warn("The sample could not be played. " + e.Message); }
    }

    void StopSample()
    {
        if (!playing) return;
        playing = false;
        foreach (RadioButton c in Cards) ((VoiceItem)c.DataContext).Sounding = false;
        sampleEnd.Stop();
        player.Stop();
        Move(false);
    }

    void Warn(string text) { MessageBox.Show(Window, text, "Svara TalkBack Control", MessageBoxButton.OK, MessageBoxImage.Warning); }

    async Task Run(string doing, string more, Action<string> work)
    {
        if (busy) return;
        busy = true;
        StopSample();
        var from = Keyboard.FocusedElement as UIElement;
        string voice = Selected, problem = null;
        SetStatus(doing, more);
        Enable(false);
        wave.Opacity = 1;
        Move(true);
        try { await Task.Run(() => work(voice)); }
        catch (Exception e) { problem = e.Message; }
        Move(false);
        busy = false;
        Look();
        (from ?? power).Focus();
        if (problem != null) Warn(problem);
    }
}

static class Program
{
    [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr window);
    [DllImport("user32.dll")] static extern bool ShowWindow(IntPtr window, int how);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr window);

    [STAThread]
    static void Main(string[] args)
    {
        if (args.Length == 1 && (args[0] == "start" || args[0] == "stop"))      // from a shortcut or script, without the window
        {
            try
            {
                if (args[0] == "stop") TalkBack.Stop();
                else if (!TalkBack.Running) TalkBack.Start(null);
            }
            catch (Exception e) { MessageBox.Show(e.Message, "Svara TalkBack"); }
            return;
        }
        bool first;
        using (new Mutex(true, "TalkBackControl", out first))
        {
            if (!first)
            {
                foreach (Process p in Process.GetProcessesByName(Process.GetCurrentProcess().ProcessName))
                    if (p.MainWindowHandle != IntPtr.Zero)
                    {
                        if (IsIconic(p.MainWindowHandle)) ShowWindow(p.MainWindowHandle, 9);
                        SetForegroundWindow(p.MainWindowHandle);
                    }
                return;
            }
            if (!TalkBack.Installed)
            {
                MessageBox.Show("Keep this app in the Svara TalkBack folder, next to \"1 Start Svara TalkBack\".", "Svara TalkBack Control");
                return;
            }
            new Application().Run(new ControlWindow().Window);
        }
    }
}
