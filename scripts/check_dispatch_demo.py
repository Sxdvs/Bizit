"""Legacy entry point; now tests the standard UI/API flow with mocked AI."""
import json
from scripts.check_demo_ai import check
if __name__ == '__main__': print(json.dumps(check(),ensure_ascii=False,indent=2))
