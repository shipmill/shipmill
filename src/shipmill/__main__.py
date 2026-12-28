"""`python -m shipmill`, as the helper scripts the gate writes run it (spec 004): the console script's own run"""

from shipmill.commands.entry import run

if __name__ == "__main__":
    run()
