#!/bin/bash
source $GITHUB_WORKSPACE/compile_script/platforms.sh
source $GITHUB_WORKSPACE/compile_script/config_path.sh
source_code_platform=$1
Is_Copy_Seeds=$2

if [[ "$source_code_platform" == "openwrt" ]]; then
  selected_platforms=("${openwrt_platforms[@]}")
elif [[ "$source_code_platform" == "immortalwrt" ]]; then
  selected_platforms=("${immortalwrt_platforms[@]}")
elif [[ "$source_code_platform" == "lede" ]]; then
  selected_platforms=("${lede_platforms[@]}")
fi

cd ..
for i in "${selected_platforms[@]}"; do
    echo $i
    config_path=$(Get_Config_Path "$source_code_platform" "$i")
    seed_path=$(Get_Seed_Path "$source_code_platform" "$i")
    if [[ "$Is_Copy_Seeds" == "true" && -f "$seed_path" ]]; then
      echo ""
      echo "generate new .config from seed for $i platform....."
      cp -a "$seed_path" openwrt/.config
      echo ""
    else
      [[ "$Is_Copy_Seeds" == "true" ]] && echo "seed not found for $i: $seed_path, use existing config"
      [ -e "$config_path" ] && cp -a "$config_path" openwrt/.config
    fi
    cd openwrt
    echo ""
    echo "make defconfig for $i platform....."
    echo "result:"
    # fullcone verify generated package configuration
    defconfig_log="$GITHUB_WORKSPACE/defconfig-$i.log"
    if ! make defconfig > "$defconfig_log" 2>&1; then
        cat "$defconfig_log"
        exit 1
    fi
    cat "$defconfig_log"
    if grep -q 'error: recursive dependency detected' "$defconfig_log"; then
        echo "Invalid package Kconfig for $i"
        exit 1
    fi
    python3 "$GITHUB_WORKSPACE/compile_script/fullcone_tuic_packages.py" check "$source_code_platform" "$i" .config || exit 1
    case "$i" in
        X86|X86_AllImages|X86_VMware)
            for package in nikki luci-app-nikki luci-i18n-nikki-zh-cn mihomo-meta tc-full fullcone-flow luci-app-accesspolicycontroller smartdns smartdns-ui luci-app-smartdns; do
                grep -Fxq "CONFIG_PACKAGE_$package=y" .config || {
                    echo "Required Nikki package dropped by defconfig: $package ($i)"
                    exit 1
                }
            done
            if grep -qE '^CONFIG_PACKAGE_(mihomo-alpha|tc-bpf|tc-tiny)=[ym]$' .config; then
                echo "Unexpected alternative provider selected for $i"
                exit 1
            fi
            ;;
    esac
    echo ""
    cd ..
    [ -n "$config_path" ] && cp -a openwrt/.config "$config_path"
done
cd openwrt
rm -rf .config
