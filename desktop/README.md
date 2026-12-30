# AgentForge Desktop

Build the existing React application with Node 24 and run the Rust shell
from the repository root. See ADR 0058 for OS prerequisites.

```sh
npm ci --prefix frontend
npm run build --prefix frontend
python desktop/prepare.py
cargo run --manifest-path desktop/Cargo.toml --features custom-protocol
```

A second launch focuses the first window. The React app keeps its normal
web deployment. The desktop window has no shell or file system capabilities.
