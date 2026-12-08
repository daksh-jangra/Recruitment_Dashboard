from setuptools import find_packages, setup


setup(
    name="recruitment_dashboard",
    version="0.3.16",
    description="Recruitment application review extension for Frappe HRMS",
    packages=find_packages(),
    include_package_data=True,
    zip_safe=False,
)
