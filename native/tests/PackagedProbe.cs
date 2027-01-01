// Test executable for the preferred engine/HprEngine.exe path. No real application imports.
using System;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Threading;

internal static class PackagedProbe
{
    private static int Main()
    {
        var server = new TcpListener(IPAddress.Loopback, 0);
        server.Start();
        var worker = new Thread(delegate()
        {
            try
            {
                while (true)
                {
                    using (var client = server.AcceptTcpClient())
                    using (var stream = client.GetStream())
                    {
                        var reader = new StreamReader(stream, Encoding.ASCII);
                        string line;
                        do { line = reader.ReadLine(); } while (!String.IsNullOrEmpty(line));
                        byte[] body = Encoding.UTF8.GetBytes("<!doctype html><meta charset=utf-8><title>Packaged probe</title><link rel=icon href='data:,'>");
                        byte[] header = Encoding.ASCII.GetBytes("HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: "
                            + body.Length + "\r\nConnection: close\r\n\r\n");
                        stream.Write(header, 0, header.Length);
                        stream.Write(body, 0, body.Length);
                    }
                }
            }
            catch (SocketException) { }
            catch (IOException) { }
        });
        worker.IsBackground = true;
        worker.Start();
        Console.WriteLine("http://127.0.0.1:" + ((IPEndPoint)server.LocalEndpoint).Port + "/" +
            Guid.NewGuid().ToString("N") + "/");
        Console.Out.Flush();
        Console.In.ReadToEnd();
        Thread.Sleep(350);
        File.WriteAllText("packaged-eof.txt", "drained");
        server.Stop();
        return 0;
    }
}
