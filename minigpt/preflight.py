"""Environment check: does not train or download anything."""
import importlib.metadata as md, json, platform, subprocess, sys
from pathlib import Path

def cpu_model():
    if sys.platform == "darwin":
        try:
            return subprocess.check_output(
                ["sysctl", "-n", "machdep.cpu.brand_string"], text=True
            ).strip()
        except (OSError, subprocess.CalledProcessError):
            return platform.processor()
    if sys.platform.startswith("linux"):
        try:
            for line in Path("/proc/cpuinfo").read_text().splitlines():
                key, _, value = line.partition(":")
                if key.strip() == "model name":
                    return value.strip()
        except OSError:
            pass
    return platform.processor() or platform.machine()


def report():
    out = {'python': sys.version, 'platform': platform.platform(), 'packages': {}, 'cpu_model': cpu_model()}
    for name in ['torch', 'numpy', 'matplotlib', 'pytest', 'psutil']:
        try: out['packages'][name] = md.version(name)
        except md.PackageNotFoundError: out['packages'][name] = 'NOT INSTALLED'
    try:
        import torch
        out.update(cuda_available=torch.cuda.is_available(), cuda_build=torch.version.cuda,
                   cpu_threads=torch.get_num_threads())
        if torch.cuda.is_available():
            out['gpu_name'] = torch.cuda.get_device_name(0)
    except ImportError:
        out['cuda_available'] = False
    root=Path(__file__).resolve().parent
    out['data_present'] = all((root/'data'/f'{s}.txt').exists() for s in ['train','val'])
    return out
if __name__ == '__main__': print(json.dumps(report(), ensure_ascii=False, indent=2))
