"""Parse native inputs in a separate process; SWMM is not thread safe."""
import subprocess
import sys
import tempfile
from pathlib import Path


def verify_input(text):
    with tempfile.TemporaryDirectory(prefix='gauge-validate-') as directory:
        source = Path(directory)/'model.inp'
        source.write_text(text, encoding='utf-8')
        try:
            result = subprocess.run([sys.executable, '-m', 'app.swmm_check', str(source)],
                                    capture_output=True, timeout=30, text=True)
        except subprocess.TimeoutExpired:
            raise ValueError('SWMM input validation exceeded 30 seconds. Reduce the model size.')
        if result.returncode:
            report = source.with_suffix('.rpt')
            details = report.read_text(errors='replace') if report.exists() else result.stderr
            errors = [line.strip() for line in details.splitlines() if 'ERROR' in line.upper()]
            raise ValueError('SWMM rejected the source model: '+(' '.join(errors)[:1500] or 'invalid engine input.'))


if __name__ == '__main__':
    from pyswmm import Simulation
    source = Path(sys.argv[1])
    with Simulation(str(source), str(source.with_suffix('.rpt')), str(source.with_suffix('.out'))):
        pass
