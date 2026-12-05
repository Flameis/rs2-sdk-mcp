"""Launcher: python server.py  (adds this folder to sys.path, then runs the rs2mcp stdio server)."""
import os, runpy, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
runpy.run_module('rs2mcp', run_name='__main__')
