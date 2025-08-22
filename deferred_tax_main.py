#!/usr/bin/env python3

import argparse
import sys
import os
from datetime import datetime, timedelta
import json
import pandas as pd
from deferred_tax_database import DeferredTaxDatabase
from deferred_tax_calculator import DeferredTaxCalculator
from deferred_tax_analyzer import DeferredTaxAnalyzer
from deferred_tax_reporter import DeferredTaxReporter

class DeferredTaxCLI:
    def __init__(self):
        self.db = DeferredTaxDatabase()
        self.calculator = DeferredTaxCalculator()
        self.analyzer = DeferredTaxAnalyzer()
        self.reporter = DeferredTaxReporter()
    
    def setup_database(self):
        """Initialize the deferred tax database"""
        print("Setting up deferred tax database...")
        try:
            self.db.init_database()
            print("[OK] Database initialized successfully")
            return True
        except Exception as e:
            print(f"[ERROR] Error initializing database: {e}")
            return False
    
    def generate_sample_data(self):
        """Generate sample data for testing"""
        print("Generating sample data...")
        try:
            self.db.generate_sample_data()
            print("[OK] Sample data generated successfully")
            return True
        except Exception as e:
            print(f"[ERROR] Error generating sample data: {e}")
            return False
    
    def calculate_deferred_taxes(self, company_id, period_id, jurisdiction=None):
        """Calculate deferred tax assets and liabilities"""
        print(f"Calculating deferred taxes for company {company_id}, period {period_id}...")
        
        try:
            result = self.calculator.calculate_deferred_taxes(company_id, period_id, jurisdiction)
            
            print(f"\nDeferred Tax Calculation Results:")
            print("-" * 50)
            print(f"Period: {result['period_id']}")
            print(f"Company ID: {result['company_id']}")
            print(f"Total DTA: ${result['total_dta']:,.2f}")
            print(f"Total DTL: ${result['total_dtl']:,.2f}")
            print(f"Net Position: ${result['net_position']:,.2f}")
            print(f"Tax Rate Used: {result['base_tax_rate']:.1%}")
            
            if result['calculations']:
                print(f"\nDetailed Calculations ({len(result['calculations'])} items):")
                print("-" * 100)
                print(f"{'Account':<12} {'Type':<20} {'Difference':<15} {'DTA':<15} {'DTL':<15} {'Val Allowance':<15}")
                print("-" * 100)
                
                for calc in result['calculations'][:10]:  # Show first 10
                    print(f"{calc['account_code']:<12} {calc['difference_type'][:19]:<20} "
                          f"${calc['difference_amount']:>12,.2f} ${calc['dta_amount']:>12,.2f} "
                          f"${calc['dtl_amount']:>12,.2f} ${calc['valuation_allowance_amount']:>12,.2f}")
                
                if len(result['calculations']) > 10:
                    print(f"... and {len(result['calculations']) - 10} more items")
            
            if 'analysis' in result:
                analysis = result['analysis']
                print(f"\nAnalysis Summary:")
                print(f"Temporary Differences: {analysis['total_temporary_differences']}")
                print(f"Permanent Differences: {analysis['total_permanent_differences']}")
                
                if 'risk_assessment' in analysis:
                    risk = analysis['risk_assessment']
                    print(f"Realization Likelihood: {risk.get('realization_likelihood', 'N/A')}")
                    print(f"Valuation Allowance Needed: ${risk.get('total_valuation_allowance_needed', 0):,.2f}")
            
            return True
            
        except Exception as e:
            print(f"[ERROR] Error calculating deferred taxes: {e}")
            return False
    
    def calculate_tax_provision(self, company_id, period_id, pretax_income, jurisdiction=None):
        """Calculate complete tax provision"""
        print(f"Calculating tax provision for ${pretax_income:,.2f} pretax income...")
        
        try:
            result = self.calculator.calculate_tax_provision(
                company_id, period_id, pretax_income, jurisdiction
            )
            
            print(f"\nTax Provision Calculation:")
            print("-" * 40)
            print(f"Pre-tax Book Income: ${result['pretax_book_income']:,.2f}")
            print(f"Permanent Differences: ${result['permanent_differences']:,.2f}")
            print(f"Temporary Differences: ${result['temporary_differences']:,.2f}")
            print(f"Taxable Income: ${result['taxable_income']:,.2f}")
            print(f"")
            print(f"Current Tax Expense: ${result['current_tax_expense']:,.2f}")
            print(f"Deferred Tax Expense/Benefit: ${result['deferred_tax_expense_benefit']:,.2f}")
            print(f"Total Tax Provision: ${result['total_tax_provision']:,.2f}")
            print(f"")
            print(f"Effective Tax Rate: {result['effective_tax_rate']:.2f}%")
            print(f"Statutory Tax Rate: {result['statutory_tax_rate']:.2f}%")
            
            return True
            
        except Exception as e:
            print(f"[ERROR] Error calculating tax provision: {e}")
            return False
    
    def analyze_differences(self, company_id, period_id, account_data_json):
        """Analyze book-tax differences"""
        print("Analyzing book-tax differences...")
        
        try:
            # Parse account data from JSON string
            account_data = json.loads(account_data_json)
            
            differences = self.analyzer.identify_book_tax_differences(
                company_id, period_id, account_data
            )
            
            if differences:
                print(f"\nIdentified {len(differences)} book-tax differences:")
                print("-" * 120)
                print(f"{'Account':<12} {'Type':<25} {'Category':<12} {'Book Amount':<15} {'Tax Amount':<15} {'Difference':<15} {'Temporary':<10}")
                print("-" * 120)
                
                for diff in differences:
                    print(f"{diff['account_code']:<12} {diff['difference_type'][:24]:<25} "
                          f"{diff['difference_category']:<12} ${diff['book_amount']:>12,.2f} "
                          f"${diff['tax_amount']:>12,.2f} ${diff['difference_amount']:>12,.2f} "
                          f"{'Yes' if diff['is_temporary'] else 'No':<10}")
                
                # Summary
                temporary_count = sum(1 for d in differences if d['is_temporary'])
                permanent_count = sum(1 for d in differences if d['is_permanent'])
                total_difference = sum(d['difference_amount'] for d in differences)
                
                print(f"\nSummary:")
                print(f"Temporary Differences: {temporary_count}")
                print(f"Permanent Differences: {permanent_count}")
                print(f"Total Difference Amount: ${total_difference:,.2f}")
                
            else:
                print("No significant differences identified")
            
            return True
            
        except Exception as e:
            print(f"[ERROR] Error analyzing differences: {e}")
            return False
    
    def generate_reversal_schedule(self, company_id, difference_id=None):
        """Generate reversal schedule"""
        print("Generating reversal schedule...")
        
        try:
            schedule = self.calculator.generate_reversal_schedule(company_id, difference_id)
            
            if not schedule.empty:
                print(f"\nReversal Schedule ({len(schedule)} items):")
                print("-" * 100)
                print(f"{'Difference ID':<20} {'Account':<12} {'Type':<20} {'Year':<6} {'Amount':<15} {'Cumulative':<15}")
                print("-" * 100)
                
                for _, row in schedule.head(20).iterrows():  # Show first 20
                    print(f"{row['difference_id'][:19]:<20} {row['account_code']:<12} "
                          f"{row['difference_type'][:19]:<20} {row['reversal_year']:<6} "
                          f"${row['reversal_amount']:>12,.2f} ${row['cumulative_reversal']:>12,.2f}")
                
                if len(schedule) > 20:
                    print(f"... and {len(schedule) - 20} more items")
                
                # Summary by year
                yearly_summary = schedule.groupby('reversal_year')['reversal_amount'].sum()
                print(f"\nSummary by Year:")
                print("-" * 30)
                for year, amount in yearly_summary.head(10).items():
                    print(f"{year}: ${amount:,.2f}")
                
            else:
                print("No reversal schedule data available")
            
            return True
            
        except Exception as e:
            print(f"[ERROR] Error generating reversal schedule: {e}")
            return False
    
    def perform_valuation_allowance_analysis(self, company_id, period_id):
        """Perform valuation allowance analysis"""
        print("Performing valuation allowance analysis...")
        
        try:
            analysis = self.analyzer.perform_valuation_allowance_analysis(company_id, period_id)
            
            if 'error' not in analysis:
                print(f"\nValuation Allowance Analysis:")
                print("-" * 50)
                print(f"Total DTAs Analyzed: {analysis['total_dta_analyzed']}")
                print(f"Total DTA Amount: ${analysis['total_dta_amount']:,.2f}")
                
                summary = analysis['summary_recommendation']
                print(f"Recommended Allowance: ${summary['total_valuation_allowance_recommended']:,.2f}")
                print(f"Allowance Percentage: {summary['allowance_percentage']:.1f}%")
                print(f"Net Realizable DTA: ${summary['net_realizable_dta']:,.2f}")
                print(f"Overall Assessment: {summary['overall_assessment']}")
                
                # Individual analyses
                if analysis['individual_analyses']:
                    print(f"\nIndividual DTA Analysis:")
                    print("-" * 100)
                    print(f"{'Account':<12} {'Type':<20} {'DTA Amount':<15} {'Likelihood':<12} {'Allowance':<15}")
                    print("-" * 100)
                    
                    for item in analysis['individual_analyses'][:10]:
                        print(f"{item['account_code']:<12} {item['difference_type'][:19]:<20} "
                              f"${item['dta_amount']:>12,.2f} {item['final_realization_likelihood']:>9.1f}% "
                              f"${item['recommended_allowance_amount']:>12,.2f}")
                
            else:
                print(f"Error: {analysis['error']}")
            
            return True
            
        except Exception as e:
            print(f"[ERROR] Error in valuation allowance analysis: {e}")
            return False
    
    def generate_report(self, company_id, period_id, report_type='summary', output_file=None):
        """Generate deferred tax reports"""
        print(f"Generating {report_type} report...")
        
        try:
            if report_type == 'summary':
                report = self.reporter.generate_deferred_tax_summary_report(company_id, period_id)
            elif report_type == 'provision':
                report = self.reporter.generate_tax_provision_report(company_id, period_id)
            else:
                print(f"Unknown report type: {report_type}")
                return False
            
            if 'error' not in report:
                # Display key information
                if report_type == 'summary':
                    print(f"\nDeferred Tax Summary Report")
                    print(f"Company: {report['report_info']['company_name']}")
                    print(f"Period: {report['report_info']['period_id']}")
                    
                    metrics = report['summary_metrics']
                    print(f"\nKey Metrics:")
                    print(f"Total DTA: ${metrics['total_dta']:,.2f}")
                    print(f"Total DTL: ${metrics['total_dtl']:,.2f}")
                    print(f"Net Position: ${metrics['net_position']:,.2f}")
                    print(f"Valuation Allowance: ${metrics['total_valuation_allowance']:,.2f}")
                    print(f"Number of Differences: {metrics['number_of_differences']}")
                    
                    # Risk assessment
                    if 'risk_assessment' in report:
                        risk = report['risk_assessment']
                        print(f"\nRisk Assessment:")
                        print(f"Overall Risk Level: {risk['overall_risk_level']}")
                        if risk['risk_factors']:
                            print("Risk Factors:")
                            for factor in risk['risk_factors']:
                                print(f"  - {factor}")
                    
                    # Recommendations
                    if report['recommendations']:
                        print(f"\nManagement Recommendations:")
                        for rec in report['recommendations']:
                            print(f"  {rec['category']} ({rec['priority']}): {rec['recommendation']}")
                
                elif report_type == 'provision':
                    if 'error' not in report:
                        print(f"\nTax Provision Report")
                        
                        summary = report['provision_summary']
                        print(f"Pre-tax Income: ${summary['pretax_book_income']:,.2f}")
                        print(f"Current Tax: ${summary['current_tax_expense']:,.2f}")
                        print(f"Deferred Tax: ${summary['deferred_tax_expense_benefit']:,.2f}")
                        print(f"Total Provision: ${summary['total_tax_provision']:,.2f}")
                        print(f"Effective Rate: {summary['effective_tax_rate']:.2f}%")
                        print(f"Statutory Rate: {summary['statutory_tax_rate']:.2f}%")
                    else:
                        print(f"Error: {report['error']}")
                        return False
                
                # Export if requested
                if output_file:
                    if output_file.endswith('.xlsx'):
                        success = self.reporter.export_to_excel(report, output_file)
                        if success:
                            print(f"[OK] Report exported to {output_file}")
                        else:
                            print(f"[ERROR] Failed to export to {output_file}")
                    elif output_file.endswith('.json'):
                        with open(output_file, 'w', encoding='utf-8') as f:
                            json.dump(report, f, indent=2, default=str)
                        print(f"[OK] Report exported to {output_file}")
                    elif output_file.endswith('.csv'):
                        csv_data = self.reporter.export_to_csv(report)
                        with open(output_file, 'w', encoding='utf-8') as f:
                            f.write(csv_data)
                        print(f"[OK] Report exported to {output_file}")
                
                return True
            else:
                print(f"Error: {report.get('error', 'Unknown error')}")
                return False
            
        except Exception as e:
            print(f"[ERROR] Error generating report: {e}")
            return False
    
    def start_dashboard(self):
        """Start the interactive dashboard"""
        print("Starting deferred tax dashboard...")
        
        try:
            import subprocess
            import sys
            
            # Check if streamlit is available
            try:
                import streamlit
            except ImportError:
                print("Error: Streamlit is not installed. Please install it with:")
                print("pip install streamlit")
                return False
            
            # Start the dashboard
            cmd = [sys.executable, "-m", "streamlit", "run", "deferred_tax_dashboard.py"]
            subprocess.run(cmd)
            
            return True
            
        except Exception as e:
            print(f"[ERROR] Error starting dashboard: {e}")
            return False
    
    def list_companies(self):
        """List available companies"""
        try:
            conn = self.db.get_connection()
            companies_df = pd.read_sql_query(
                "SELECT company_code, company_name, tax_jurisdiction, corporate_tax_rate FROM companies",
                conn
            )
            conn.close()
            
            if not companies_df.empty:
                print("Available Companies:")
                print("-" * 80)
                print(f"{'Code':<12} {'Name':<30} {'Jurisdiction':<15} {'Tax Rate':<10}")
                print("-" * 80)
                
                for _, company in companies_df.iterrows():
                    print(f"{company['company_code']:<12} {company['company_name'][:29]:<30} "
                          f"{company['tax_jurisdiction']:<15} {company['corporate_tax_rate']:.1%}")
            else:
                print("No companies found in database")
            
            return True
            
        except Exception as e:
            print(f"[ERROR] Error listing companies: {e}")
            return False
    
    def list_periods(self, company_id):
        """List available periods for a company"""
        try:
            conn = self.db.get_connection()
            periods_df = pd.read_sql_query(
                """SELECT period_id, period_name, fiscal_year, quarter, is_closed 
                   FROM financial_periods 
                   WHERE company_id = ? 
                   ORDER BY fiscal_year DESC, quarter DESC""",
                conn, params=[company_id]
            )
            conn.close()
            
            if not periods_df.empty:
                print(f"Available Periods for Company {company_id}:")
                print("-" * 60)
                print(f"{'Period ID':<12} {'Name':<20} {'Year':<6} {'Quarter':<8} {'Status':<8}")
                print("-" * 60)
                
                for _, period in periods_df.iterrows():
                    status = "Closed" if period['is_closed'] else "Open"
                    print(f"{period['period_id']:<12} {period['period_name']:<20} "
                          f"{period['fiscal_year']:<6} {period['quarter']:<8} {status:<8}")
            else:
                print(f"No periods found for company {company_id}")
            
            return True
            
        except Exception as e:
            print(f"[ERROR] Error listing periods: {e}")
            return False

def main():
    parser = argparse.ArgumentParser(description='Deferred Tax Asset/Liability Calculator')
    subparsers = parser.add_subparsers(dest='command', help='Available commands')
    
    # Setup command
    setup_parser = subparsers.add_parser('setup', help='Initialize the deferred tax database')
    
    # Sample data command
    sample_parser = subparsers.add_parser('sample', help='Generate sample data')
    
    # Calculate command
    calc_parser = subparsers.add_parser('calculate', help='Calculate deferred taxes')
    calc_parser.add_argument('company_id', type=int, help='Company ID')
    calc_parser.add_argument('period_id', help='Period ID (e.g., 2024Q4)')
    calc_parser.add_argument('--jurisdiction', help='Tax jurisdiction code')
    
    # Provision command
    provision_parser = subparsers.add_parser('provision', help='Calculate tax provision')
    provision_parser.add_argument('company_id', type=int, help='Company ID')
    provision_parser.add_argument('period_id', help='Period ID')
    provision_parser.add_argument('pretax_income', type=float, help='Pre-tax book income')
    provision_parser.add_argument('--jurisdiction', help='Tax jurisdiction code')
    
    # Analyze command
    analyze_parser = subparsers.add_parser('analyze', help='Analyze book-tax differences')
    analyze_parser.add_argument('company_id', type=int, help='Company ID')
    analyze_parser.add_argument('period_id', help='Period ID')
    analyze_parser.add_argument('account_data', help='Account data as JSON string')
    
    # Reversal command
    reversal_parser = subparsers.add_parser('reversal', help='Generate reversal schedule')
    reversal_parser.add_argument('company_id', type=int, help='Company ID')
    reversal_parser.add_argument('--difference-id', help='Specific difference ID')
    
    # Valuation allowance command
    va_parser = subparsers.add_parser('valuation', help='Valuation allowance analysis')
    va_parser.add_argument('company_id', type=int, help='Company ID')
    va_parser.add_argument('period_id', help='Period ID')
    
    # Report command
    report_parser = subparsers.add_parser('report', help='Generate reports')
    report_parser.add_argument('company_id', type=int, help='Company ID')
    report_parser.add_argument('period_id', help='Period ID')
    report_parser.add_argument('--type', choices=['summary', 'provision'], default='summary', help='Report type')
    report_parser.add_argument('--output', help='Output file path')
    
    # List commands
    list_parser = subparsers.add_parser('list', help='List companies or periods')
    list_parser.add_argument('type', choices=['companies', 'periods'], help='What to list')
    list_parser.add_argument('--company-id', type=int, help='Company ID (for periods)')
    
    # Dashboard command
    dashboard_parser = subparsers.add_parser('dashboard', help='Start interactive dashboard')
    
    # Parse arguments
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        return
    
    # Initialize CLI
    cli = DeferredTaxCLI()
    
    # Execute command
    success = False
    
    if args.command == 'setup':
        success = cli.setup_database()
    
    elif args.command == 'sample':
        success = cli.generate_sample_data()
    
    elif args.command == 'calculate':
        success = cli.calculate_deferred_taxes(args.company_id, args.period_id, args.jurisdiction)
    
    elif args.command == 'provision':
        success = cli.calculate_tax_provision(args.company_id, args.period_id, args.pretax_income, args.jurisdiction)
    
    elif args.command == 'analyze':
        success = cli.analyze_differences(args.company_id, args.period_id, args.account_data)
    
    elif args.command == 'reversal':
        success = cli.generate_reversal_schedule(args.company_id, args.difference_id)
    
    elif args.command == 'valuation':
        success = cli.perform_valuation_allowance_analysis(args.company_id, args.period_id)
    
    elif args.command == 'report':
        success = cli.generate_report(args.company_id, args.period_id, args.type, args.output)
    
    elif args.command == 'list':
        if args.type == 'companies':
            success = cli.list_companies()
        elif args.type == 'periods':
            if args.company_id:
                success = cli.list_periods(args.company_id)
            else:
                print("Error: --company-id required for listing periods")
    
    elif args.command == 'dashboard':
        success = cli.start_dashboard()
    
    # Exit with appropriate code
    sys.exit(0 if success else 1)

if __name__ == '__main__':
    main()