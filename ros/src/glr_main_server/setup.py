from setuptools import setup

package_name = 'glr_main_server'
setup(
    name=package_name,
    version='0.1.0',
    packages=[package_name],
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    entry_points={'console_scripts': [
        'main_server_node = glr_main_server.main_server_node:main',
        'bridge_selftest = glr_main_server.bridge_selftest:main',
        'mock_limo_node = glr_main_server.mock_limo:main',
        'limo_state_bridge = glr_main_server.limo_state_bridge:main',
    ]},
)
