#include <iostream>
#include <fstream>
#include <string>
#include <random>
#include <algorithm>
using namespace std;    

void processGenerator()
{
    // Variables
    string path;
    int numProcesses = 0;
    float MeanAr = 0, StdAr = 0, MeanBr = 0, StdBr = 0, lambda = 0;

    // Ask for file path
    cout << "Enter full path: ";
    getline(cin, path);

    // Remove quotes if the path was copied with "Copy as path"
    if (path.size() >= 2 && path.front() == '"' && path.back() == '"')
        path = path.substr(1, path.size() - 2);

    ifstream input(path);

    // Check if file can be opened
    if (!input)
    {
        cout << "Cannot open file: 'Can be wrong path' " << path << endl;
        return;
    }

    // Reading the number of processes
    input >> numProcesses;

    // Reading the mean and standard deviation for arrival time
    input >> MeanAr >> StdAr;

    // Reading the mean and standard deviation for burst time
    input >> MeanBr >> StdBr;

    // Reading lambda for priority distribution
    input >> lambda;

    // Check that the file was read correctly and the values are valid
    if (!input || numProcesses <= 0 || StdAr <= 0 || StdBr <= 0 || lambda <= 0)
    {
        cout << "Invalid values in input file" << endl;
        return;
    }

    // Output the values to check if the file is read correctly
    cout << "Number of processes: " << numProcesses << endl;
    cout << "Arrival Time Distribution: Mean = " << MeanAr << ", StdDev = " << StdAr << endl;
    cout << "Burst Time Distribution: Mean = " << MeanBr << ", StdDev = " << StdBr << endl;
    cout << "Priority Distribution (λ): " << lambda << endl;

    // Random number generator setup
    random_device rd;
    mt19937 gen(rd());  // Mersenne Twister generator

    // Create normal distributions based on the mean and stddev
    normal_distribution<float> distAr(MeanAr, StdAr);  // For Arrival time
    normal_distribution<float> distBr(MeanBr, StdBr);  // For Burst time
    poisson_distribution<int> distPriority(lambda); // For Priority (Poisson -> whole numbers)

    // Open output file for writing the results
    ofstream outputFile("processes_output.txt");

    if (!outputFile) {
        cout << "Error opening output file!" << endl;
        return;
    }

    // Write the number of processes to the first line of the output file
    outputFile << numProcesses << endl;

    // Generate process details and write to the file
    for (int i = 0; i < numProcesses; i++)
    {
        float randomArrival = max(0.0f, distAr(gen));   // arrival can't be negative
        float randomBurst = max(1.0f, distBr(gen));     // burst at least 1
        int randomPriority = distPriority(gen);

        // Write process details to the output file
        outputFile << (i + 1) << " "
            << randomArrival << " "
            << randomBurst << " "
            << randomPriority << endl;
    }

    // Close the output file
    outputFile.close();

    // Inform the user that the data has been written
    cout << "Process details have been written to 'processes_output.txt'" << endl;
}

int main()
{
    processGenerator();
    return 0;
}
