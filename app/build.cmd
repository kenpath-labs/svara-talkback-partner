@rem Makes "Svara TalkBack Control.exe" with the compiler that comes with Windows.
@rem Usage: build.cmd ["where\to\put\Svara TalkBack Control.exe"]. It has to end up next to the "program" folder.
@set "OUT=%~1"
@if not defined OUT set "OUT=%~dp0..\Svara TalkBack Control.exe"
@"%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:winexe /optimize+ /codepage:65001 /win32icon:"%~dp0app.ico" /resource:"%~dp0app.ico",app.ico /resource:"%~dp0Window.xaml",Window.xaml /lib:"%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\WPF" /r:PresentationFramework.dll /r:PresentationCore.dll /r:WindowsBase.dll /r:System.Xaml.dll /r:System.Web.Extensions.dll /out:"%OUT%" "%~dp0TalkBackControl.cs"