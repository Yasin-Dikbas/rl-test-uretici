' Entry point used instead of the Visual Studio application framework (My.Application),
' so the original Form1 sources compile with vbc.exe without changes.
Module Program
    <STAThread()>
    Sub Main()
        Application.EnableVisualStyles()
        Application.Run(New Form1())
    End Sub
End Module
