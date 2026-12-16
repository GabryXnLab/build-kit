# mkDevShell: devShell di un progetto (Rust dal suo rust-toolchain.toml e/o moduli opzionali).
#
#   build-kit.lib.mkDevShell {
#     system = "x86_64-linux";
#     withRust = true;                        # false per progetti senza Rust (es. Node, Python)
#     toolchain = ./rust-toolchain.toml;      # null: rust stable di rust-overlay
#     modules = [ "gpui" "android" "go" "node" "python" ]; # tutti facoltativi
#     android = { sdk = null; buildTools = [ "36.0.0" ]; ndk = [ "27.3.13750724" ]; };   # facoltativo
#     extraPackages = [ ];                    # facoltativo
#   }
{ pkgs
, system ? null
, toolchain ? null
, withRust ? true
, modules ? [ ]
, android ? { }
, extraPackages ? [ ]
, go ? pkgs.go
}:
let
  has = m: builtins.elem m modules;
  rust =
    if toolchain == null then pkgs.rust-bin.stable.latest.default
    else pkgs.rust-bin.fromRustupToolchainFile toolchain;
  gpui = import ./gpui.nix { inherit pkgs; };
  droid = import ./android.nix ({ inherit pkgs; } // android);
  # Toolchain Rust, cache di compilazione, header di sistema per i crate -sys (pkg-config) e libclang per bindgen.
  rustBase = [ rust pkgs.rust-analyzer pkgs.sccache pkgs.pkg-config pkgs.cmake pkgs.perl pkgs.clang ];
  # Strumenti comuni che i test si aspettano di trovare (su NixOS non ci sono in /usr/bin).
  common = [ pkgs.openssl pkgs.tmux pkgs.procps pkgs.which pkgs.git pkgs.jq ];
in
pkgs.mkShell ({
  packages = common ++ extraPackages
    ++ pkgs.lib.optionals withRust rustBase
    ++ pkgs.lib.optionals (has "gpui") (gpui.runtime ++ gpui.build)
    ++ pkgs.lib.optionals (has "android") droid.packages
    ++ pkgs.lib.optionals (has "go") [ go ]
    ++ pkgs.lib.optionals (has "node") [ pkgs.nodejs_24 pkgs.pnpm ]
    ++ pkgs.lib.optionals (has "python") [ pkgs.python3 pkgs.uv ];
}
// pkgs.lib.optionalAttrs withRust { LIBCLANG_PATH = "${pkgs.libclang.lib}/lib"; }
// pkgs.lib.optionalAttrs (has "gpui") gpui.env
// pkgs.lib.optionalAttrs (has "android") droid.env)
