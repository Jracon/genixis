{
  description = "My declarative configuration for Nix-enabled systems.";

  inputs = {
    agenix = {
      url = "github:ryantm/agenix";
      inputs.nixpkgs.follows = "nixpkgs";
    };

    disko = {
      url = "github:nix-community/disko";
      inputs.nixpkgs.follows = "nixpkgs";
    };

    home-manager = {
      url = "github:nix-community/home-manager";
      inputs.nixpkgs.follows = "nixpkgs";
    };

    homebrew-cask = {
      url = "github:homebrew/homebrew-cask";
      flake = false;
    };

    homebrew-core = {
      url = "github:homebrew/homebrew-core";
      flake = false;
    };

    invidious = {
      url = "github:iv-org/invidious";
      flake = false;
    };

    llm-agents.url = "github:numtide/llm-agents.nix";

    nix-cachyos-kernel.url = "github:xddxdd/nix-cachyos-kernel/release";

    nix-darwin = {
      url = "github:nix-darwin/nix-darwin";
      inputs.nixpkgs.follows = "nixpkgs";
    };

    nix-homebrew.url = "github:zhaofengli/nix-homebrew";

    nix-vscode-extensions = {
      url = "github:nix-community/nix-vscode-extensions";
      inputs.nixpkgs.follows = "nixpkgs";
    };

    nixpkgs.url = "github:nixos/nixpkgs/nixpkgs-unstable";

    themes = {
      url = "git+https://forgejo.local.jracon.xyz/jracon/themes";
      inputs.nixpkgs.follows = "nixpkgs";
    };
  };

  outputs =
    {
      self,
      agenix,
      disko,
      home-manager,
      homebrew-cask,
      homebrew-core,
      invidious,
      llm-agents,
      nix-cachyos-kernel,
      nix-darwin,
      nix-homebrew,
      nix-vscode-extensions,
      nixpkgs,
      themes,
      ...
    }:
    let
      # expands each directory in a module list into every .nix file beneath it (recursively);
      # files and non-path modules pass through, and a mistyped path fails evaluation
      expandModules = nixpkgs.lib.concatMap (
        module:
        if builtins.isPath module && nixpkgs.lib.pathIsDirectory module then
          nixpkgs.lib.filter (nixpkgs.lib.hasSuffix ".nix") (nixpkgs.lib.filesystem.listFilesRecursive module)
        else
          [
            module
          ]
      );

      generateDiskoModules =
        local:
        if local ? "disk-layout" then
          [
            ./disk-layouts/${local.disk-layout}.nix

            disko.nixosModules.disko
          ]
        else
          [ ];

      # Home Manager program set is chosen by platform: Darwin -> cli+darwin+gui; NixOS -> cli+nixos (+gui)
      homeModules =
        {
          gui,
          isDarwin,
          palette ? "violet",
        }:
        expandModules (
          [
            ./home.nix
            ./modules/programs/cli

            agenix.homeManagerModules.default
            {
              _module.args = {
                inherit themes;
              };
              genixis.palette.name = palette;
            }
          ]
          ++ (
            if isDarwin then
              [
                ./modules/programs/darwin
                ./modules/programs/gui
              ]
            else if gui then
              [
                ./modules/programs/gui
                ./modules/programs/nixos
              ]
            else
              [
                ./modules/programs/nixos
              ]
          )
        );

      users = {
        jademeskill = {
          name = "jademeskill";
        };
      };

      darwinConfiguration =
        hostname:
        let
          system = "aarch64-darwin";
          user = users.jademeskill;
        in
        nix-darwin.lib.darwinSystem {
          inherit system;

          modules = [
            ./common/agenix.nix
            ./common/base.nix
            ./common/darwin.nix
            ./common/home-manager.nix
            ./common/homebrew.nix
            ./common/llm-agents.nix
            ./common/nixpkgs.nix

            agenix.darwinModules.default
            home-manager.darwinModules.home-manager
            nix-homebrew.darwinModules.nix-homebrew
          ];
          specialArgs = {
            inherit
              agenix
              homebrew-cask
              homebrew-core
              hostname
              llm-agents
              nix-vscode-extensions
              self
              system
              user
              ;

            homeModules = homeModules {
              gui = true;
              isDarwin = true;
            };
            homeUsers = [
              user.name
            ];
          };
        };

      diskoConfiguration =
        let
          local = import ./lib/read-local.nix [ /tmp/etc/nixos/local.nix ];
          system = "x86_64-linux";
        in
        nixpkgs.lib.nixosSystem {
          inherit system;

          modules =
            generateDiskoModules local
            ++ (
              if builtins.pathExists /tmp/etc/nixos/configuration.nix then
                [
                  /tmp/etc/nixos/configuration.nix
                ]
              else
                [
                  ./common/dummy-configuration.nix
                ]
            );
          specialArgs = {
            inherit local;
          };
        };

      homeManagerConfiguration =
        username:
        let
          local = import ./lib/read-local.nix [
            /etc/nixos/local.nix
            /etc/nix-darwin/local.nix
          ];
          system = builtins.currentSystem;
          pkgs = nixpkgs.legacyPackages.${system};
        in
        # standalone, for non-NixOS machines; NixOS and Darwin hosts get Home Manager through their system config
        home-manager.lib.homeManagerConfiguration {
          inherit pkgs;

          extraSpecialArgs = {
            inherit nix-vscode-extensions;
          };
          modules = [
            ./common/nixpkgs.nix

            {
              home.username = username;
              programs.home-manager.enable = true; # provides the CLI used by rehome
            }
          ]
          ++ homeModules {
            gui = local.gui or false;
            isDarwin = pkgs.stdenv.hostPlatform.isDarwin;
          }
          ++ import ./lib/user-module.nix username;
        };

      nixosConfiguration =
        {
          homeUsers ? [ ],
          palette ? "violet",
          roleModules,
        }:
        hostModules:
        let
          local = import ./lib/read-local.nix [ /etc/nixos/local.nix ];
          system = "x86_64-linux";
        in
        nixpkgs.lib.nixosSystem {
          inherit system;

          modules = [
            ./common/base.nix
            ./common/home-manager.nix
            ./common/nixos.nix
            ./common/nixpkgs.nix

            home-manager.nixosModules.home-manager
          ]
          ++ expandModules (roleModules ++ hostModules)
          ++ (
            if builtins.pathExists /etc/nixos/configuration.nix then
              [
                /etc/nixos/configuration.nix
              ]
            else
              [
                ./common/dummy-configuration.nix
              ]
          )
          ++ generateDiskoModules local;
          specialArgs = {
            inherit
              agenix
              invidious
              llm-agents
              local
              nix-cachyos-kernel
              nix-vscode-extensions
              system
              ;

            homeModules = homeModules {
              inherit palette;

              gui = local.gui or false;
              isDarwin = false;
            };
            homeUsers = [
              "root"
            ]
            ++ homeUsers;
          };
        };

      desktopConfiguration = nixosConfiguration {
        homeUsers = [
          users.jademeskill.name
        ];
        palette = "moss";
        roleModules = [
          ./common/gaming.nix
          ./common/llm-agents.nix
          ./common/plasma.nix
          ./common/ssh.nix
        ];
      };

      serverRoleModules = [
        ./common/agenix.nix
        ./common/ssh.nix

        agenix.nixosModules.default
      ];

      serverConfiguration = nixosConfiguration {
        roleModules = serverRoleModules;
      };

      # a server with a "dev" user for remote development
      devServerConfiguration = nixosConfiguration {
        homeUsers = [
          "dev"
        ];
        roleModules = serverRoleModules ++ [
          ./common/llm-agents.nix
          ./common/wezterm-cli.nix
        ];
      };

      # the caddy build of the gate check and the devShell: it carries the
      # cloudflare dns module, because the Caddyfile names the module and
      # stock caddy refuses the file at parse time. The deployed image
      # caddybuilds/caddy-cloudflare carries the same module
      caddyGate =
        pkgs:
        pkgs.caddy.withPlugins {
          plugins = [ "github.com/caddy-dns/cloudflare@v0.2.1" ];
          hash = "sha256-VXJHoE2ZCV02PyGP1pSAPvawXEXb0jw/79du6nXQR6U=";
        };
    in
    {
      checks =
        nixpkgs.lib.genAttrs
          [
            "aarch64-darwin"
            "x86_64-linux"
          ]
          (
            system:
            {
              # the project tool: go test runs in checkPhase (lib/project-package.nix),
              # so the flake check runs the tests of the rewrite on every system it
              # evaluates for
              project = nixpkgs.legacyPackages.${system}.callPackage ./lib/project-package.nix { };
            }
            # the gate and report checks of the workflows (docs/ci.md)
            // import ./lib/checks.nix {
              inherit self;
              pkgs = nixpkgs.legacyPackages.${system};
              caddy = caddyGate nixpkgs.legacyPackages.${system};
              # the eval entry of the host-toplevels check (lib/checks.nix)
              nixosSystem = nixpkgs.lib.nixosSystem;
            }
          );
      darwinConfigurations = {
        m2pro-mbp = darwinConfiguration "m2pro-mbp";
      };
      # the network-bound check tools of the reports job: they read their
      # vulnerability databases over the network, so they run outside the
      # sandbox of a check derivation (docs/ci.md)
      packages =
        nixpkgs.lib.genAttrs
          [
            "aarch64-darwin"
            "x86_64-linux"
          ]
          (system: {
            govulncheck = nixpkgs.legacyPackages.${system}.govulncheck;
            trivy = nixpkgs.legacyPackages.${system}.trivy;
          });
      devShells =
        nixpkgs.lib.genAttrs
          [
            "aarch64-darwin"
            "x86_64-linux"
          ]
          (system: {
            # the pinned editor tools of this repository
            default = nixpkgs.legacyPackages.${system}.mkShellNoCC {
              # the shell holds no C compiler, and the Go module uses no cgo:
              # a direct go test builds the same pure-Go stdlib as the
              # checkPhase of the project package (lib/project-package.nix)
              env.CGO_ENABLED = "0";
              packages = [
                (caddyGate nixpkgs.legacyPackages.${system})
              ]
              ++ (with nixpkgs.legacyPackages.${system}; [
                basedpyright
                delve
                go
                gopls
                nixd
                nixfmt
                prettier
                ruff
                shellcheck
                shfmt
                stylua
                python3Packages.vulture
                yamllint
              ]);
            };
          });
      formatter = nixpkgs.lib.genAttrs [
        "aarch64-darwin"
        "x86_64-linux"
      ] (system: nixpkgs.legacyPackages.${system}.nixfmt-tree);
      homeConfigurations = {
        jademeskill = homeManagerConfiguration "jademeskill";
        root = homeManagerConfiguration "root";
      };
      nixosConfigurations =
        # each host is named after its output (the configuration's own networking.hostName still wins)
        nixpkgs.lib.mapAttrs
          (
            hostName: configuration:
            configuration.extendModules {
              modules = [
                {
                  networking.hostName = nixpkgs.lib.mkDefault hostName;
                }
              ];
            }
          )
          {
            desktop = desktopConfiguration [
              ./modules/hardware/cachyos-kernel.nix
              ./modules/hardware/windows-dual-boot.nix
              ./modules/services/tailscale/client.nix
            ];
            media = serverConfiguration [
              ./modules/services/reticulum.nix
              ./modules/services/syncthing.nix
              ./modules/services/tailscale
              ./modules/virtualisation/oci-containers/media-downloaders
              ./modules/virtualisation/oci-containers/media-managers
              ./modules/virtualisation/oci-containers/media-servers
              ./modules/virtualisation/podman.nix
            ];
            services = devServerConfiguration [
              ./modules/hardware/user-slice-memory.nix
              ./modules/hardware/watchdog.nix
              ./modules/hardware/zram.nix
              ./modules/services/backup
              ./modules/services/dispatcher
              ./modules/services/sandbox-tier.nix
              ./modules/services/reticulum.nix
              ./modules/services/syncthing.nix
              ./modules/services/tailscale
              ./modules/virtualisation/oci-containers/actualbudget
              ./modules/virtualisation/oci-containers/agentsview
              ./modules/virtualisation/oci-containers/caddy
              ./modules/virtualisation/oci-containers/continuwuity
              ./modules/virtualisation/oci-containers/dawarich
              ./modules/virtualisation/oci-containers/forgejo
              ./modules/virtualisation/oci-containers/invidious
              ./modules/virtualisation/oci-containers/languagetool.nix
              ./modules/virtualisation/oci-containers/mealie
              ./modules/virtualisation/oci-containers/monica
              ./modules/virtualisation/oci-containers/radicale
              ./modules/virtualisation/oci-containers/vaultwarden
              ./modules/virtualisation/oci-containers/wger
              ./modules/virtualisation/podman.nix
            ];
          }
        # install-time only, so it keeps the installer's hostname
        // {
          disko = diskoConfiguration;
        };
    };
}
