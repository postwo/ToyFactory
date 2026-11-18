"""kit_transfer 를 어디서 실행해도 import 되게 한다."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
