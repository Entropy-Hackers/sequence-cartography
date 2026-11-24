import shutil
import subprocess

import pytest

FPS = 25
CUTS = [150, 300, 450]
FRAMES = 600


@pytest.fixture(scope="session")
def testclip(tmp_path_factory):
    """24 s at 25 fps with hard cuts at frames 150, 300 and 450 -- the film
    of deploy/revival/scripts/make-testclip.sh, from the ffmpeg at hand."""
    if shutil.which("ffmpeg") is None:
        pytest.skip("needs ffmpeg")
    path = tmp_path_factory.mktemp("media") / "testclip.mp4"
    size = "size=320x180:rate=25"
    subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc2={size}:duration=6", "-f", "lavfi", "-i", f"smptebars={size}:duration=6",
         "-f", "lavfi", "-i", f"mandelbrot={size}", "-f", "lavfi", "-i", f"rgbtestsrc={size}:duration=6",
         "-filter_complex", "[2]trim=duration=6,setpts=PTS-STARTPTS[m];[0][1][m][3]concat=n=4:v=1:a=0,format=yuv420p",
         "-c:v", "libx264", "-y", str(path)],
        check=True, timeout=120,
    )
    return path
