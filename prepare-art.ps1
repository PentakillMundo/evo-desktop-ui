param([switch]$TraceMaskOnly)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
Add-Type -ReferencedAssemblies (@([Drawing.Bitmap].Assembly.Location,[Drawing.Color].Assembly.Location) + @(Get-ChildItem $PSHOME -Filter "System.Private.Windows*.dll" | ForEach-Object FullName)) -TypeDefinition @'
using System;
using System.Drawing;
using System.Drawing.Imaging;
public static class BoardArt {
 public static void BuildTraceMask(string art, string outputPath) {
  using(var source = new Bitmap(art))
  using(var mask = new Bitmap(source.Width, source.Height, PixelFormat.Format32bppArgb)) {
   if(source.Size != new Size(1672,941)) throw new ArgumentException("Unexpected art dimensions");
   var coverage = new int[source.Width * source.Height];
   for(int y=0;y<source.Height;y++) for(int x=0;x<source.Width;x++) {
    if(x>=630 && x<=1044 && y>=242 && y<=639) continue;
    var pixel = source.GetPixel(x,y);
    int chroma = Math.Min(pixel.R,pixel.B) - pixel.G;
    coverage[y*source.Width+x] = Math.Max(0,Math.Min(255,(chroma-8)*7));
   }
   for(int y=0;y<source.Height;y++) for(int x=0;x<source.Width;x++) {
    if(x>=630 && x<=1044 && y>=242 && y<=639) continue;
    int alpha = coverage[y*source.Width+x];
    // Keep a narrow fringe around the source artwork, including pale cores next to purple edges.
    for(int dy=-2;dy<=2;dy++) for(int dx=-2;dx<=2;dx++) {
     int distance = Math.Abs(dx)+Math.Abs(dy);
     if(distance==0 || distance>2 || x+dx<0 || x+dx>=source.Width || y+dy<0 || y+dy>=source.Height) continue;
     alpha = Math.Max(alpha,(coverage[(y+dy)*source.Width+x+dx]*(3-distance))/5);
    }
    if(alpha>0) mask.SetPixel(x,y,Color.FromArgb(alpha,255,255,255));
   }
   mask.Save(outputPath,ImageFormat.Png);
  }
 }
 public static void Build(string purple, string white, string plate, string mask) {
  using(var p = new Bitmap(purple))
  using(var w = new Bitmap(white))
  using(var output = new Bitmap(p.Width,p.Height))
  using(var logo = new Bitmap(102,150)) {
   if(p.Size != new Size(1672,941) || p.Size != w.Size) throw new ArgumentException("Unexpected art dimensions");
   for(int y=0;y<p.Height;y++) for(int x=0;x<p.Width;x++) {
    var c=p.GetPixel(x,y);
    int floor=Math.Min(c.R,Math.Min(c.G,c.B));
    int highest=Math.Max(c.R,Math.Max(c.G,c.B));
    int n=(int)(0.76*floor + 0.07*highest);
    if(x>=785 && x<887 && y>=366 && y<516) {
     int a=Math.Max(0,Math.Min(255,(w.GetPixel(x,y).R-85)*3));
     logo.SetPixel(x-785,y-366,Color.FromArgb(a,255,255,255));
     if(a>0 || highest-floor>24) n=Math.Min(n,17);
    }
    output.SetPixel(x,y,Color.FromArgb(n,n,n));
   }
   output.Save(plate,ImageFormat.Png);
   logo.Save(mask,ImageFormat.Png);
  }
 }
}
'@
$a=Join-Path $PSScriptRoot 'assets'
$purple=Join-Path $a 'evo-motherboard-glow-purple.png'
if (-not $TraceMaskOnly) {
 [BoardArt]::Build($purple,(Join-Path $a 'evo-motherboard-glow-white.png'),(Join-Path $a 'board-plate.png'),(Join-Path $a 'logo-mask.png'))
}
[BoardArt]::BuildTraceMask($purple,(Join-Path $a 'trace-mask.png'))
