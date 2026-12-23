' White box test runner for the given Snake Game (Form1).
' Each test creates a fresh Form1, drives its private handlers through reflection
' (key press, timer tick) and checks its private state. Message boxes ("You Lost")
' are read and closed by a watcher thread, so the tests run without a person.
' Output: console table, build\sonuclar.txt and a screenshot per test in ekran\.

Imports System.Collections.Generic
Imports System.IO
Imports System.Reflection
Imports System.Text
Imports System.Threading
Imports System.Windows.Automation

Module SnakeTests

    Private Const Flags As BindingFlags = BindingFlags.NonPublic Or BindingFlags.Public Or BindingFlags.Instance
    Private ReadOnly Messages As New List(Of String)
    Private _watching As Boolean = True
    Private _form As Form1

#Region "Message box watcher"
    ' Uses Microsoft UI Automation to find the message boxes of this process,
    ' read their text and press their OK button.
    ' A message box is owned by the game window, so it is a child of that window in the tree.
    Private Sub Watch()
        Dim own As New PropertyCondition(AutomationElement.ProcessIdProperty, Diagnostics.Process.GetCurrentProcess().Id)
        Dim dialog As New PropertyCondition(AutomationElement.ClassNameProperty, "#32770")
        While _watching
            Try
                For Each window As AutomationElement In AutomationElement.RootElement.FindAll(TreeScope.Children, own)
                    CloseMessageBox(window.FindFirst(TreeScope.Children, dialog))
                Next
            Catch ex As ElementNotAvailableException
                ' the window closed while it was being read
            End Try
            Thread.Sleep(30)
        End While
    End Sub

    Private Sub CloseMessageBox(ByVal box As AutomationElement)
        If box IsNot Nothing Then
            Dim parts As New List(Of String)
            For Each text As AutomationElement In box.FindAll(TreeScope.Descendants,
                    New PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.Text))
                parts.Add(text.Current.Name)
            Next
            SyncLock Messages
                Messages.Add(String.Join(" ", parts.ToArray()))
            End SyncLock
            Dim ok = box.FindFirst(TreeScope.Descendants,
                    New PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.Button))
            CType(ok.GetCurrentPattern(InvokePattern.Pattern), InvokePattern).Invoke()
            Thread.Sleep(100)
        End If
    End Sub
#End Region

#Region "Access to Form1"
    Private Function GetField(ByVal name As String) As Object
        Return GetType(Form1).GetField(name, Flags).GetValue(_form)
    End Function

    Private Sub CallPrivate(ByVal name As String, ByVal ParamArray args() As Object)
        GetType(Form1).GetMethod(name, Flags).Invoke(_form, args)
    End Sub

    Private Function Length() As Integer
        Return CInt(GetField("lenght_of_Snake"))
    End Function

    Private Function Segment(ByVal index As Integer) As PictureBox
        Return CType(GetField("snake"), PictureBox())(index)
    End Function

    Private Function Head() As PictureBox
        Return Segment(0)
    End Function

    Private Function Mouse() As PictureBox
        Return CType(GetField("Mouse"), PictureBox)
    End Function

    Private Sub Press(ByVal key As Char)
        CallPrivate("Form1_KeyPress", _form, New KeyPressEventArgs(key))
    End Sub

    Private Sub PressAndHold(ByVal key As Char)
        Press(key)
        _form.tm_SnakeMover.Stop() ' ticks are given by the test, one by one
    End Sub

    Private Sub Tick()
        CallPrivate("tm_SnakeMover_Tick", _form, EventArgs.Empty)
        Application.DoEvents()
    End Sub

    Private Sub MouseAway()
        ' Corner of the field, away from the paths used by the tests.
        Mouse().Left = _form.pb_Field.Left + 1
        Mouse().Top = _form.pb_Field.Top + 1
    End Sub

    Private Sub NewGame()
        _form = New Form1()
        _form.StartPosition = FormStartPosition.Manual
        _form.Location = New Point(50, 50)
        _form.Show() ' Form1_Load: create_head, Create_mouse
        _form.tm_SnakeMover.Stop() ' Enabled=True in the designer
        Application.DoEvents()
        SyncLock Messages
            Messages.Clear()
        End SyncLock
    End Sub

    Private Function Shown() As String
        SyncLock Messages
            Return If(Messages.Count = 0, "-", String.Join(" | ", Messages.ToArray()))
        End SyncLock
    End Function

    Private Function MessageCount() As Integer
        SyncLock Messages
            Return Messages.Count
        End SyncLock
    End Function

    Private Sub DriveIntoLeftWall()
        PressAndHold("a"c)
        For i As Integer = 1 To 100
            Tick()
            If MessageCount() > 0 Then Exit For
        Next
    End Sub
#End Region

#Region "Test cases"
    Private Function TcS1() As String()
        Dim field = _form.pb_Field
        Dim m = Mouse()
        Dim ok = Length() = 1 AndAlso Head() IsNot Nothing AndAlso Segment(1) IsNot Nothing _
            AndAlso Head().Left = (field.Left + field.Right) \ 2 _
            AndAlso Head().Top = (field.Top + field.Bottom) \ 2 _
            AndAlso _form.Controls.Contains(m) _
            AndAlso m.Left >= field.Left AndAlso m.Right <= field.Right _
            AndAlso m.Top >= field.Top AndAlso m.Bottom <= field.Bottom
        Return {"Oyun açılışı", "Yılan alanın ortasında başlar, fare alanın içinde oluşur",
                String.Format("Baş ({0},{1}), uzunluk indeksi {2}, fare ({3},{4})",
                              Head().Left, Head().Top, Length(), m.Left, m.Top), Verdict(ok)}
    End Function

    Private Function TcS2() As String()
        MouseAway()
        Dim x = Head().Left, y = Head().Top
        PressAndHold("d"c)
        Tick()
        Dim right = Head().Left = x + 10 AndAlso Head().Top = y
        PressAndHold("s"c)
        Tick()
        Dim down = Head().Left = x + 10 AndAlso Head().Top = y + 10
        Return {"Yön tuşları (d, s)", "d ile baş 10 piksel sağa, s ile 10 piksel aşağı gider",
                String.Format("Baş ({0},{1}) -> ({2},{3})", x, y, Head().Left, Head().Top),
                Verdict(right AndAlso down)}
    End Function

    Private Function TcS3() As String()
        MouseAway()
        DriveIntoLeftWall()
        Dim ok = Shown() = "You Lost" AndAlso Not _form.tm_SnakeMover.Enabled
        Return {"Duvara çarpma", "Sol duvara çarpınca ""You Lost"" mesajı çıkar, oyun durur",
                String.Format("Mesaj: {0}; zamanlayıcı çalışıyor: {1}", Shown(), _form.tm_SnakeMover.Enabled),
                Verdict(ok)}
    End Function

    Private Function TcS4() As String()
        PressAndHold("d"c)
        Mouse().Left = Head().Left + 10
        Mouse().Top = Head().Top
        Tick()
        Dim grew = Length() = 2
        Dim visible = grew AndAlso _form.Controls.Contains(Segment(2))
        Return {"Fareyi yiyince uzama", "Uzunluk 1 artar ve yeni parça ekranda görünür",
                String.Format("Uzunluk indeksi {0}; yeni parça forma eklendi: {1}", Length(), visible),
                Verdict(visible)}
    End Function

    Private Function TcS5() As String()
        MouseAway()
        DriveIntoLeftWall()
        Dim lost = Shown()
        Press("w"c)
        Dim stopped = Not _form.tm_SnakeMover.Enabled
        _form.tm_SnakeMover.Stop()
        Return {"Kaybettikten sonra tuşa basma", "Oyun bittikten sonra yılan yeniden hareket etmez",
                String.Format("Mesaj: {0}; w sonrası zamanlayıcı çalışıyor: {1}", lost, Not stopped),
                Verdict(lost = "You Lost" AndAlso stopped)}
    End Function

    Private Function TcS6() As String()
        MouseAway()
        Dim x = Head().Left
        PressAndHold("D"c) ' Caps Lock on
        Tick()
        Return {"Büyük harf tuş (Caps Lock açık)", "D tuşu da yılanı sağa götürür",
                String.Format("Baş x: {0} -> {1}", x, Head().Left), Verdict(Head().Left = x + 10)}
    End Function

    Private Function Verdict(ByVal ok As Boolean) As String
        Return If(ok, "PASS", "FAIL")
    End Function
#End Region

    <STAThread()>
    Function Main() As Integer
        Dim watcher As New Thread(AddressOf Watch) With {.IsBackground = True}
        watcher.Start()
        Dim cases As New List(Of KeyValuePair(Of String, Func(Of String())))
        cases.Add(New KeyValuePair(Of String, Func(Of String()))("TC-S1", AddressOf TcS1))
        cases.Add(New KeyValuePair(Of String, Func(Of String()))("TC-S2", AddressOf TcS2))
        cases.Add(New KeyValuePair(Of String, Func(Of String()))("TC-S3", AddressOf TcS3))
        cases.Add(New KeyValuePair(Of String, Func(Of String()))("TC-S4", AddressOf TcS4))
        cases.Add(New KeyValuePair(Of String, Func(Of String()))("TC-S5", AddressOf TcS5))
        cases.Add(New KeyValuePair(Of String, Func(Of String()))("TC-S6", AddressOf TcS6))

        Dim root = Environment.CurrentDirectory
        Directory.CreateDirectory(Path.Combine(root, "ekran"))
        Directory.CreateDirectory(Path.Combine(root, "build"))
        Dim report As New StringBuilder()
        Dim failed = 0
        For Each item In cases
            NewGame()
            Dim row As String()
            Try
                row = item.Value.Invoke()
            Catch ex As Exception
                row = {item.Key, "-", ex.GetBaseException().Message, "FAIL"}
            End Try
            Using picture As New Bitmap(_form.Width, _form.Height)
                _form.DrawToBitmap(picture, New Rectangle(0, 0, _form.Width, _form.Height))
                picture.Save(Path.Combine(root, "ekran\" & item.Key & ".png"), Imaging.ImageFormat.Png)
            End Using
            _form.Close()
            _form.Dispose()
            If row(3) = "FAIL" Then failed += 1
            Dim line = String.Join(vbTab, {item.Key, row(0), row(1), row(2), row(3)})
            report.AppendLine(line)
            Console.WriteLine(line)
        Next
        _watching = False
        File.WriteAllText(Path.Combine(root, "build\sonuclar.txt"), report.ToString(), New UTF8Encoding(False))
        Console.WriteLine("{0} test, {1} PASS, {2} FAIL", cases.Count, cases.Count - failed, failed)
        Return 0
    End Function

End Module
