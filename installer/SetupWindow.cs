using System;
using System.ComponentModel;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Reflection;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Threading;
using Microsoft.Win32;

internal sealed class SetupWindow : Window
{
    private const string UninstallKey =
        @"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\{6F1C1E2B-6C62-4B9B-9B9A-D2C1A1C10007}_is1";

    private readonly StackPanel content;
    private readonly SplashArtwork artwork;
    private readonly DispatcherTimer timer;
    private readonly string workingDirectory;
    private readonly string progressPath;
    private readonly bool allUsers;
    private int frame;
    private bool finished;

    internal int ExitCode { get; private set; }

    internal SetupWindow(string[] args)
    {
        allUsers = Array.Exists(args, arg => arg.Equals("/ALLUSERS", StringComparison.OrdinalIgnoreCase))
            || (!Array.Exists(args, arg => arg.Equals("/CURRENTUSER", StringComparison.OrdinalIgnoreCase))
                && IsMachineInstall());
        workingDirectory = Path.Combine(Path.GetTempPath(), "ClipTool-Setup-" + Guid.NewGuid().ToString("N"));
        progressPath = Path.Combine(workingDirectory, "ClipTool-progress.txt");

        Title = "Установка ClipTool";
        WindowStartupLocation = WindowStartupLocation.CenterScreen;
        WindowStyle = WindowStyle.None;
        AllowsTransparency = true;
        Background = Brushes.Transparent;
        ResizeMode = ResizeMode.NoResize;
        SizeToContent = SizeToContent.WidthAndHeight;
        FontFamily = new FontFamily("Segoe UI");
        FontSize = 14;

        artwork = new SplashArtwork { Width = 192, Height = 192 };
        content = new StackPanel { Width = artwork.Width };
        content.Children.Add(artwork);
        Content = content;

        timer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(30) };
        timer.Tick += AnimateSplash;
        Loaded += StartInstall;
        Closing += delegate(object sender, CancelEventArgs e) { e.Cancel = !finished; };
        Closed += delegate { timer.Stop(); };
    }

    private static bool IsMachineInstall()
    {
        if (!Environment.Is64BitOperatingSystem)
            return false;
        using (var machine = RegistryKey.OpenBaseKey(RegistryHive.LocalMachine, RegistryView.Registry64))
        using (var key = machine.OpenSubKey(UninstallKey))
            return key != null;
    }

    private void AnimateSplash(object sender, EventArgs e)
    {
        artwork.Angle = (artwork.Angle + 4) % 360;
        if (++frame % 6 == 0)
        {
            try
            {
                if (File.Exists(progressPath))
                {
                    int value;
                    if (int.TryParse(File.ReadAllText(progressPath), NumberStyles.None,
                                     CultureInfo.InvariantCulture, out value)
                        && value > artwork.Progress && value <= 100)
                        artwork.Progress = Math.Min(99, value);
                }
            }
            catch (IOException)
            {
                // Inno Setup can be writing a new percentage at the same time.
            }
        }
        artwork.InvalidateVisual();
    }

    private void StartInstall(object sender, RoutedEventArgs args)
    {
        Loaded -= StartInstall;
        timer.Start();
        var worker = new BackgroundWorker();
        worker.DoWork += delegate(object source, DoWorkEventArgs e) { e.Result = Install(); };
        worker.RunWorkerCompleted += delegate(object source, RunWorkerCompletedEventArgs e)
        {
            timer.Stop();
            finished = true;
            if (e.Error == null && (int)e.Result == 0)
            {
                artwork.Progress = 100;
                artwork.InvalidateVisual();
                timer.Tick -= AnimateSplash;
                timer.Tick += delegate { Close(); };
                timer.Interval = TimeSpan.FromMilliseconds(200);
                timer.Start();
            }
            else
            {
                var win32 = e.Error as Win32Exception;
                ExitCode = e.Error == null ? (int)e.Result : 1;
                ShowFailure(win32 != null && win32.NativeErrorCode == 1223
                    ? "Установка отменена в окне разрешений Windows."
                    : e.Error != null ? e.Error.Message : "Установка не завершена. Код: " + ExitCode);
            }
            worker.Dispose();
        };
        worker.RunWorkerAsync();
    }

    private void ShowFailure(string message)
    {
        var panel = new StackPanel();
        panel.Children.Add(new TextBlock
        {
            Text = message,
            TextWrapping = TextWrapping.Wrap,
            TextAlignment = TextAlignment.Center,
            Foreground = new SolidColorBrush(Color.FromRgb(51, 41, 66)),
            FontWeight = FontWeights.SemiBold
        });
        var close = new Button
        {
            Content = "Закрыть",
            Padding = new Thickness(14, 5, 14, 5),
            Margin = new Thickness(0, 10, 0, 0),
            HorizontalAlignment = HorizontalAlignment.Center
        };
        close.Click += delegate { Close(); };
        panel.Children.Add(close);
        content.Children.Add(new Border
        {
            Background = Brushes.White,
            CornerRadius = new CornerRadius(14),
            Margin = new Thickness(0, 5, 0, 0),
            Padding = new Thickness(12),
            Child = panel
        });
        close.Focus();
    }

    private int Install()
    {
        Directory.CreateDirectory(workingDirectory);
        var installerPath = Path.Combine(workingDirectory, "ClipTool-Payload.exe");
        try
        {
            using (var payload = Assembly.GetExecutingAssembly().GetManifestResourceStream("ClipTool.Payload"))
            using (var installer = File.Create(installerPath))
            {
                if (payload == null)
                    throw new InvalidOperationException("В Setup отсутствует пакет ClipTool.");
                payload.CopyTo(installer);
            }
            File.WriteAllText(progressPath, "");
            var installMode = allUsers ? "/ALLUSERS" : "/CURRENTUSER";
            var language = CultureInfo.CurrentUICulture.TwoLetterISOLanguageName == "ru" ? "russian" : "english";
            var options = installMode + " /LANG=" + language
                + " /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS /SP-";
            using (var process = Process.Start(new ProcessStartInfo(installerPath, options)
            {
                UseShellExecute = true,
                WorkingDirectory = workingDirectory
            }))
            {
                if (process == null)
                    throw new InvalidOperationException("Не удалось запустить установку ClipTool.");
                process.WaitForExit();
                return process.ExitCode;
            }
        }
        finally
        {
            DeleteTemporaryFile(installerPath);
            DeleteTemporaryFile(progressPath);
            try { Directory.Delete(workingDirectory); }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }
    }

    private static void DeleteTemporaryFile(string path)
    {
        try { File.Delete(path); }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
    }

    [STAThread]
    private static int Main(string[] args)
    {
        var window = new SetupWindow(args);
        new Application().Run(window);
        return window.ExitCode;
    }
}

internal sealed class SplashArtwork : FrameworkElement
{
    private static readonly Brush Background = new LinearGradientBrush(
        new GradientStopCollection
        {
            new GradientStop(Color.FromRgb(130, 85, 231), 0),
            new GradientStop(Color.FromRgb(130, 85, 231), 0.5),
            new GradientStop(Colors.White, 0.5),
            new GradientStop(Colors.White, 1)
        }, new Point(0, 0), new Point(1, 0));
    // The original ClipTool mark consists of two concentric ellipses.
    private static readonly Brush MarkOuter = new SolidColorBrush(Color.FromRgb(30, 26, 43));
    private static readonly Brush MarkInner = new SolidColorBrush(Color.FromRgb(139, 92, 246));
    private static readonly Pen Outline = new Pen(new SolidColorBrush(Color.FromRgb(228, 218, 247)), 1.0);
    private static readonly Pen Track = new Pen(new SolidColorBrush(Color.FromRgb(232, 223, 249)), 3.2);
    private static readonly Pen Fill = MakeRingPen(Color.FromRgb(130, 85, 231), 3.2);

    internal int Progress { get; set; }
    internal double Angle { get; set; }

    protected override void OnRender(DrawingContext drawing)
    {
        var center = new Point(ActualWidth / 2, ActualHeight / 2);
        drawing.DrawRoundedRectangle(Background, null, new Rect(RenderSize), 18, 18);
        drawing.DrawEllipse(Brushes.White, Outline, center, 33, 33);
        drawing.DrawEllipse(null, Track, center, 27, 27);

        if (Progress == 0)
        {
            DrawArc(drawing, Fill, center, Angle - 90, 50);
        }
        else if (Progress == 100)
        {
            drawing.DrawEllipse(null, Fill, center, 27, 27);
        }
        else
        {
            double sweep = Progress * 3.6;
            DrawArc(drawing, Fill, center, -90, sweep);

        }

        drawing.DrawEllipse(MarkOuter, null, center, 18, 18);
        drawing.DrawEllipse(MarkInner, null, center, 9.6, 9.6);
    }

    private static Pen MakeRingPen(Color color, double width)
    {
        var pen = new Pen(new SolidColorBrush(color), width)
        {
            StartLineCap = PenLineCap.Round,
            EndLineCap = PenLineCap.Round
        };
        pen.Freeze();
        return pen;
    }

    private static void DrawArc(DrawingContext drawing, Pen pen, Point center, double start, double sweep)
    {
        const double radius = 27.0;
        var geometry = new StreamGeometry();
        using (var path = geometry.Open())
        {
            path.BeginFigure(RingPoint(center, radius, start), false, false);
            path.ArcTo(RingPoint(center, radius, start + sweep), new Size(radius, radius),
                       0, sweep > 180, SweepDirection.Clockwise, true, false);
        }
        drawing.DrawGeometry(null, pen, geometry);
    }

    private static Point RingPoint(Point center, double radius, double angle)
    {
        double radians = angle * Math.PI / 180;
        return new Point(center.X + radius * Math.Cos(radians), center.Y + radius * Math.Sin(radians));
    }
}
